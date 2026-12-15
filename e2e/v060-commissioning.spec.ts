import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import {
  createProject,
  createTenantUser,
  inviteTenantMember,
  newApiContext,
} from './fixtures/api'

/**
 * v0.6.0 弱电智能化专业履约闭环 E2E（真实栈：nginx -> FastAPI -> PostgreSQL/Redis）。
 *
 * 正向：专业系统 -> 设备/点位/绑定 -> WBS/任务/施工记录/工程量 ->
 *       调试执行(FAIL 同事务登记问题) -> 整改 -> 复测通过 -> 分项验收 ->
 *       履约汇总独立指标 -> 对象级追溯。
 * 负向：跨项目引用 422、成员无 execute 403、非法状态 409、重复执行 409、
 *       验收自审 422、验收前置未满足 422、重复签署 409、匿名 401。
 *
 * 全部断言通过真实 HTTP API 与一处真实 UI 冒烟完成，无 Mock。
 */

interface SystemObj {
  id: string
}
interface EquipmentObj {
  id: string
}
interface PointObj {
  id: string
}
interface CommissioningTask {
  id: string
  status: string
  result: string | null
  issue_id: string | null
  items: Array<{ id: string; name: string }>
}
interface AcceptanceObj {
  id: string
  status: string
  version: number
}
interface Compliance {
  task_completion_rate: number | null
  commissioning_test_pass_rate: number | null
  issue_closure_rate: number | null
  acceptance_pass_rate: number | null
  commissioning_tasks_total: number
  commissioning_tasks_passed: number
  commissioning_tasks_failed: number
  issues_open: number
  issues_closed: number
  acceptances_total: number
  acceptances_passed: number
  systems: Array<{
    system_id: string
    points_total: number
    points_tested: number
    tasks_total: number
    tasks_passed: number
    tasks_failed: number
  }>
}

async function apiCall<T>(
  token: string,
  method: 'GET' | 'POST' | 'PATCH',
  path: string,
  data?: unknown,
): Promise<{ status: number; body: T | null }> {
  const api: APIRequestContext = await newApiContext()
  try {
    const opts = {
      headers: { Authorization: `Bearer ${token}` },
      data: data === undefined ? undefined : data,
    }
    const res =
      method === 'GET'
        ? await api.get(path, opts)
        : method === 'POST'
          ? await api.post(path, opts)
          : await api.patch(path, opts)
    let body: unknown = null
    const text = await res.text()
    if (text) {
      try {
        body = JSON.parse(text)
      } catch {
        body = text
      }
    }
    return { status: res.status(), body: body as T | null }
  } finally {
    await api.dispose()
  }
}

/** Register a user in their own tenant, then invite + log them into `tenantId`. */
async function memberWithRole(
  label: string,
  owner: { token: string; tenantId: string; tenantCode: string },
  roleCodes: string[],
): Promise<{ token: string; email: string }> {
  const user = await createTenantUser({ label })
  const invite = await apiCall<{ id: string }>(
    owner.token,
    'POST',
    `/api/v1/tenants/${owner.tenantId}/memberships`,
    { email: user.email, full_name: `E2E ${label}`, role_codes: roleCodes },
  )
  expect(invite.status, JSON.stringify(invite.body)).toBe(201)
  const login = await apiCall<{ access_token: string }>(
    user.token,
    'POST',
    '/api/v1/auth/login',
    { email: user.email, password: user.password, tenant_code: owner.tenantCode },
  )
  expect(login.status, JSON.stringify(login.body)).toBe(200)
  return { token: login.body?.access_token as string, email: user.email }
}

test.describe('v0.6.0 专业履约闭环专项', () => {
  test('调试->整改->复测->验收全链路 + 隔离/权限/状态负向', async ({
    page,
  }: { page: Page }) => {
    const owner = await createTenantUser({ label: 'v060owner' })
    const project = await createProject(owner.token, { name: '弱电智能化项目' })
    const pid = project.id

    // ---- 1. 专业系统 / 设备 / 点位 / 绑定 -------------------------------
    const system = (
      await apiCall<SystemObj>(owner.token, 'POST', `/api/v1/projects/${pid}/systems`, {
        code: 'SYS-CCTV',
        name: '视频监控系统',
      })
    ).body as SystemObj
    expect(system.id).toBeTruthy()

    const device = (
      await apiCall<EquipmentObj>(owner.token, 'POST', `/api/v1/projects/${pid}/equipment`, {
        code: 'EQ-CAM-01',
        name: '枪式摄像机',
        system_id: system.id,
        category: 'equipment',
        quantity: '1',
        unit: 'set',
      })
    ).body as EquipmentObj
    const installed = await apiCall<{ status: string }>(
      owner.token,
      'POST',
      `/api/v1/equipment/${device.id}/transitions`,
      { to_status: 'installed', reason: 'mounted on wall' },
    )
    expect(installed.status).toBe(200)

    const point = (
      await apiCall<PointObj>(owner.token, 'POST', `/api/v1/projects/${pid}/points`, {
        code: 'PT-1F-001',
        name: '一层东门摄像机点位',
        system_id: system.id,
        floor: '1F',
        room: '东门',
      })
    ).body as PointObj
    expect(point.id).toBeTruthy()

    const binding = await apiCall<{ id: string }>(
      owner.token,
      'POST',
      `/api/v1/equipment/${device.id}/bindings`,
      { equipment_id: device.id, point_id: point.id, quantity: '1' },
    )
    expect(binding.status).toBe(201)

    // ---- 2. WBS / 施工任务 / 施工记录 / 工程量 ---------------------------
    const wbs = (
      await apiCall<{ id: string }>(owner.token, 'POST', `/api/v1/projects/${pid}/wbs/nodes`, {
        code: 'W-1F',
        name: '一层施工',
        node_type: 'floor',
      })
    ).body as { id: string }
    const task = (
      await apiCall<{ id: string }>(owner.token, 'POST', `/api/v1/projects/${pid}/tasks`, {
        code: 'T-INSTALL-01',
        name: '摄像机安装',
        task_type: 'install',
        system_id: system.id,
        point_id: point.id,
        wbs_node_id: wbs.id,
      })
    ).body as { id: string }
    const record = await apiCall<{ id: string }>(
      owner.token,
      'POST',
      `/api/v1/projects/${pid}/construction-records`,
      {
        record_code: 'CR-001',
        record_date: '2026-12-16',
        content: '一层东门摄像机立杆安装完成',
        record_type: 'install',
        point_id: point.id,
        equipment_id: device.id,
        task_id: task.id,
        work_quantity: '1',
        quantity_unit: 'set',
      },
    )
    expect(record.status).toBe(201)
    const quantity = (
      await apiCall<{ id: string }>(owner.token, 'POST', `/api/v1/projects/${pid}/quantities`, {
        code: 'Q-CAM',
        name: '摄像机安装',
        unit: 'set',
        planned_quantity: '10',
      })
    ).body as { id: string }
    const approved = await apiCall<{ status: string }>(
      owner.token,
      'POST',
      `/api/v1/quantities/${quantity.id}/approve`,
      { approved_quantity: '10', reason: 'baseline', version: 1 },
    )
    expect(approved.status).toBe(200)

    // ---- 3. 调试执行 FAIL（同事务登记问题）------------------------------
    const created = await apiCall<CommissioningTask>(
      owner.token,
      'POST',
      `/api/v1/projects/${pid}/commissioning/tasks`,
      {
        task_code: 'CT-001',
        name: '一层东门摄像机调试',
        system_id: system.id,
        point_id: point.id,
        items: [
          { name: '通电自检', required: true },
          { name: '图像清晰度', required: true },
          { name: '夜间红外效果', required: false },
        ],
      },
    )
    expect(created.status, JSON.stringify(created.body)).toBe(201)
    const testTask = created.body as CommissioningTask
    expect(testTask.status).toBe('planned')

    const itemIds = Object.fromEntries(testTask.items.map((i) => [i.name, i.id]))
    const executed = await apiCall<CommissioningTask>(
      owner.token,
      'POST',
      `/api/v1/commissioning/tasks/${testTask.id}/execute`,
      {
        items: [
          { item_id: itemIds['通电自检'], result: 'pass' },
          { item_id: itemIds['图像清晰度'], result: 'fail', note: '偏暗' },
          { item_id: itemIds['夜间红外效果'], result: 'not_applicable' },
        ],
        result_note: '图像偏暗，需调整光圈',
        issue: {
          issue_code: 'QI-E2E-001',
          issue_title: '摄像机图像偏暗',
          severity: 'medium',
          rectification_deadline: '2026-12-20',
        },
      },
    )
    expect(executed.status, JSON.stringify(executed.body)).toBe(200)
    expect(executed.body?.status).toBe('failed')
    expect(executed.body?.result).toBe('fail')
    const issueId = executed.body?.issue_id as string
    expect(issueId).toBeTruthy()

    // 重复执行被拒（幂等/不可覆盖）
    const repeat = await apiCall<{ code: string }>(
      owner.token,
      'POST',
      `/api/v1/commissioning/tasks/${testTask.id}/execute`,
      { result: 'pass' },
    )
    expect(repeat.status).toBe(409)
    expect(repeat.body?.code).toBe('commissioning_invalid_transition')

    // 历史不可覆盖
    const history = await apiCall<Array<{ to_status: string }>>(
      owner.token,
      'GET',
      `/api/v1/commissioning/tasks/${testTask.id}/history`,
    )
    expect(history.status).toBe(200)
    expect((history.body ?? []).map((r) => r.to_status)).toEqual(['planned', 'failed'])

    // ---- 4. 整改 -> 复测（原结论保留）----------------------------------
    // owner 自己承担整改（既有策略：持有 quality.issue.accept 者可自审）。
    const me = await apiCall<{ user_id: string }>(owner.token, 'GET', '/api/v1/auth/me')
    expect(me.status).toBe(200)
    const assign = await apiCall<{ status: string }>(
      owner.token,
      'POST',
      `/api/v1/issues/${issueId}/assign`,
      { assignee_user_id: me.body?.user_id, reason: 'own the fix' },
    )
    expect(assign.status, JSON.stringify(assign.body)).toBe(200)
    const start = await apiCall<{ status: string }>(
      owner.token,
      'POST',
      `/api/v1/issues/${issueId}/rectify/start`,
    )
    expect(start.status, JSON.stringify(start.body)).toBe(200)
    const rectification = await apiCall<{ id: string }>(
      owner.token,
      'POST',
      `/api/v1/issues/${issueId}/rectifications`,
      { description: '调整光圈并重新标定', evidence_note: '现场照片' },
    )
    expect(rectification.status, JSON.stringify(rectification.body)).toBe(201)
    const reinspection = await apiCall<{ result: string }>(
      owner.token,
      'POST',
      `/api/v1/issues/${issueId}/reinspections`,
      { result: 'passed', opinion: '复测正常' },
    )
    expect(reinspection.status, JSON.stringify(reinspection.body)).toBe(201)
    const closed = await apiCall<{ status: string }>(
      owner.token,
      'POST',
      `/api/v1/issues/${issueId}/accept`,
      { acceptance_result: '整改验收通过', reason: 'retest ok' },
    )
    expect(closed.status, JSON.stringify(closed.body)).toBe(200)
    expect(closed.body?.status).toBe('closed')

    // 复测任务：原任务保持 failed/fail
    const retest = await apiCall<CommissioningTask>(
      owner.token,
      'POST',
      `/api/v1/commissioning/tasks/${testTask.id}/retest`,
      { task_code: 'CT-001-R', reason: '整改后复测' },
    )
    expect(retest.status, JSON.stringify(retest.body)).toBe(201)
    const retestTask = retest.body as CommissioningTask
    expect(retestTask.status).toBe('planned')
    expect(retestTask.issue_id).toBe(issueId)

    const original = await apiCall<CommissioningTask>(
      owner.token,
      'GET',
      `/api/v1/commissioning/tasks/${testTask.id}`,
    )
    expect(original.body?.status).toBe('failed')
    expect(original.body?.result).toBe('fail')

    const retestItems = Object.fromEntries(retestTask.items.map((i) => [i.name, i.id]))
    const retestExecuted = await apiCall<CommissioningTask>(
      owner.token,
      'POST',
      `/api/v1/commissioning/tasks/${retestTask.id}/execute`,
      {
        items: [
          { item_id: retestItems['通电自检'], result: 'pass' },
          { item_id: retestItems['图像清晰度'], result: 'pass' },
          { item_id: retestItems['夜间红外效果'], result: 'pass' },
        ],
        result_note: '光圈已调整，图像正常',
      },
    )
    expect(retestExecuted.status, JSON.stringify(retestExecuted.body)).toBe(200)
    expect(retestExecuted.body?.status).toBe('passed')

    // ---- 5. 对象推进到 tested/accepted，准备验收 -------------------------
    const pointTransition = await apiCall<{ status: string }>(
      owner.token,
      'POST',
      `/api/v1/points/${point.id}/transitions`,
      { to_status: 'tested', reason: 'commissioned' },
    )
    expect(pointTransition.status).toBe(200)

    // ---- 6. 分项验收：提交人不能自签 ------------------------------------
    const acceptance = await apiCall<AcceptanceObj>(
      owner.token,
      'POST',
      `/api/v1/projects/${pid}/acceptances`,
      {
        acceptance_code: 'AC-E2E-001',
        name: '一层东门摄像机点位验收',
        point_id: point.id,
        scope_note: '点位及绑定设备',
        acceptance_date: '2026-12-16',
      },
    )
    expect(acceptance.status, JSON.stringify(acceptance.body)).toBe(201)
    const acc = acceptance.body as AcceptanceObj
    expect(acc.status).toBe('draft')

    const submitted = await apiCall<AcceptanceObj>(
      owner.token,
      'POST',
      `/api/v1/acceptances/${acc.id}/submit`,
    )
    expect(submitted.status, JSON.stringify(submitted.body)).toBe(200)

    const selfDecide = await apiCall<{ code: string }>(
      owner.token,
      'POST',
      `/api/v1/acceptances/${acc.id}/decide`,
      { decision: 'accepted', conclusion: '合格', version: submitted.body?.version ?? 2 },
    )
    expect(selfDecide.status).toBe(422)
    expect(selfDecide.body?.code).toBe('acceptance_self_review_forbidden')

    // 第二个租户管理员作为独立签署人
    const inspector = await memberWithRole('v060insp', owner, ['tenant_admin'])
    const decided = await apiCall<AcceptanceObj>(
      inspector.token,
      'POST',
      `/api/v1/acceptances/${acc.id}/decide`,
      {
        decision: 'accepted',
        conclusion: '点位验收合格',
        version: submitted.body?.version ?? 2,
      },
    )
    expect(decided.status, JSON.stringify(decided.body)).toBe(200)
    expect(decided.body?.status).toBe('accepted')

    // 重复签署被拒
    const again = await apiCall<{ code: string }>(
      inspector.token,
      'POST',
      `/api/v1/acceptances/${acc.id}/decide`,
      { decision: 'rejected', reject_reason: 'x', version: (decided.body?.version ?? 3) },
    )
    expect(again.status).toBe(409)

    // ---- 7. 履约汇总（独立口径）与追溯 ----------------------------------
    const compliance = await apiCall<Compliance>(
      owner.token,
      'GET',
      `/api/v1/projects/${pid}/compliance`,
    )
    expect(compliance.status).toBe(200)
    const summary = compliance.body as Compliance
    expect(summary.commissioning_tasks_total).toBe(2)
    expect(summary.commissioning_tasks_passed).toBe(1)
    expect(summary.commissioning_tasks_failed).toBe(1)
    expect(summary.acceptances_total).toBe(1)
    expect(summary.acceptances_passed).toBe(1)
    expect(summary.acceptance_pass_rate).toBe(1)
    expect(summary.commissioning_test_pass_rate).toBe(0.5)
    // 四类指标独立：任务完成率不受测试通过率影响（本项目施工任务未完成）
    expect(summary.task_completion_rate).not.toBe(summary.commissioning_test_pass_rate)
    const sysCounts = summary.systems.find((s) => s.system_id === system.id)
    expect(sysCounts?.points_tested).toBe(1)
    expect(sysCounts?.tasks_passed).toBe(1)
    expect(sysCounts?.tasks_failed).toBe(1)

    // 对象级追溯：该点位的调试任务（含复测）可按点位过滤
    const pointTasks = await apiCall<{ items: CommissioningTask[] }>(
      owner.token,
      'GET',
      `/api/v1/projects/${pid}/commissioning/tasks?point_id=${point.id}`,
    )
    expect(pointTasks.status).toBe(200)
    expect(pointTasks.body?.items).toHaveLength(2)

    // ---- 8. 负向：跨项目引用 -------------------------------------------
    const other = await createProject(owner.token, { name: '另一个项目' })
    const otherPoint = (
      await apiCall<PointObj>(owner.token, 'POST', `/api/v1/projects/${other.id}/points`, {
        code: 'PT-X-001',
        name: '其他项目点位',
      })
    ).body as PointObj
    const crossProject = await apiCall<{ code: string }>(
      owner.token,
      'POST',
      `/api/v1/projects/${other.id}/commissioning/tasks`,
      {
        task_code: 'CT-X-001',
        name: '跨项目引用',
        system_id: system.id, // 属于 pid，而非 other.id
        point_id: otherPoint.id,
      },
    )
    expect(crossProject.status).toBe(422)
    expect(crossProject.body?.code).toBe('commissioning_object_mismatch')

    // ---- 9. 负向：成员无 execute / 无 manage ---------------------------
    const member = await memberWithRole('v060member', owner, ['member'])
    const memberExecute = await apiCall<{ code: string }>(
      member.token,
      'POST',
      `/api/v1/commissioning/tasks/${testTask.id}/retest`,
      { task_code: 'CT-001-R2', reason: 'member cannot' },
    )
    expect(memberExecute.status).toBe(403)
    expect(memberExecute.body?.code).toBe('permission_denied')
    const memberDecide = await apiCall<{ code: string }>(
      member.token,
      'POST',
      `/api/v1/acceptances/${acc.id}/decide`,
      { decision: 'accepted', conclusion: 'x', version: 99 },
    )
    expect(memberDecide.status).toBe(403)

    // ---- 10. 负向：验收前置未满足 --------------------------------------
    const untestedPoint = (
      await apiCall<PointObj>(owner.token, 'POST', `/api/v1/projects/${pid}/points`, {
        code: 'PT-1F-002',
        name: '未调试点位',
        system_id: system.id,
        floor: '1F',
      })
    ).body as PointObj
    const earlyAcc = await apiCall<AcceptanceObj>(
      owner.token,
      'POST',
      `/api/v1/projects/${pid}/acceptances`,
      {
        acceptance_code: 'AC-E2E-002',
        name: '未调试点位验收',
        point_id: untestedPoint.id,
        acceptance_date: '2026-12-16',
      },
    )
    expect(earlyAcc.status).toBe(201)
    const earlySubmit = await apiCall<{ code: string; details?: unknown }>(
      owner.token,
      'POST',
      `/api/v1/acceptances/${(earlyAcc.body as AcceptanceObj).id}/submit`,
    )
    expect(earlySubmit.status).toBe(422)
    expect(earlySubmit.body?.code).toBe('acceptance_preconditions_unmet')

    // ---- 11. 负向：匿名 -------------------------------------------------
    const anon = await apiCall<{ code: string }>('', 'GET', `/api/v1/projects/${pid}/compliance`)
    expect(anon.status).toBe(401)

    // ---- 12. UI 冒烟：登录 -> 项目 -> 调试验收标签页 ---------------------
    await page.goto('/login')
    await page.getByLabel('邮箱').fill(owner.email)
    await page.getByLabel('密码').fill(owner.password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/dashboard')
    await page.goto(`/projects/${pid}`)
    await page.getByRole('tab', { name: /调试验收|专业履约|调试验收与验收/ }).click({
      timeout: 15_000,
    })
    await expect(page.getByText('CT-001').first()).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText('AC-E2E-001').first()).toBeVisible({ timeout: 15_000 })
  })
})
