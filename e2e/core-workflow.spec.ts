import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { createTenantUser, inviteTenantMember, newApiContext, readError } from './fixtures/api'

/**
 * v0.2.0 core business workflow driven through the real UI end to end:
 *
 *   enterprise admin logs in -> creates a project -> adds a project manager ->
 *   creates a milestone -> creates and assigns a task -> updates task progress
 *   -> registers an issue -> remediates and closes it -> completes the project
 *   -> archives it -> verifies the audit trail.
 *
 * Tenant-isolation and lifecycle guarantees are then asserted at the HTTP layer
 * against the same real stack: a cross-tenant user is denied access to the
 * project/task/issue, and reopening an archived project is refused by the state
 * machine (archived is terminal).
 */
async function login(page: Page, email: string, password: string): Promise<void> {
  await page.goto('/login')
  await page.getByLabel('邮箱').fill(email)
  await page.getByLabel('密码').fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await page.waitForURL('**/dashboard')
}

/** Transition the project to `to` through the status-change modal; waits for the real 200. */
async function transitionTo(page: Page, label: string, to: string, reason?: string): Promise<void> {
  await page.getByRole('button', { name: '状态变更' }).click()
  const dialog = page.getByRole('dialog', { name: '项目状态变更' })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('combobox').click()
  await page.getByText(label).last().click()
  if (reason) {
    await dialog.getByLabel('原因说明').fill(reason)
  }
  const transitionResponse = page.waitForResponse(
    (res) => res.url().includes('/transition') && res.request().method() === 'POST',
  )
  await dialog.getByRole('button', { name: '确认变更' }).click()
  const resp = await transitionResponse
  expect(resp.status()).toBe(200)
  const body = (await resp.json()) as { status: string }
  expect(body.status).toBe(to)
}

/**
 * Pick a tenant member from an antd Select. The member option label is
 * rendered as `full_name（email）`; `inviteTenantMember` sets full_name to the
 * `label` option and returns email, so we build the composite label.
 *
 * The select's placeholder span intercepts pointer events, so we click the
 * underlying combobox input by its form id instead.
 */
async function pickTenantMember(page: Page, comboboxId: string, member: { label: string; email: string }): Promise<void> {
  await page.locator(`#${comboboxId}`).click()
  await page.getByText(`${member.label}（${member.email}）`).last().click()
}

/**
 * v0.4.0 helper: create a construction record for `taskId`, submit it and have
 * it confirmed — all through the real API. Task completion evidence requires a
 * confirmed record, so the UI approval step depends on this existing first.
 */
async function createConfirmedRecord(
  token: string,
  tenantId: string,
  projectId: string,
  taskId: string,
): Promise<{ id: string; status: string }> {
  const api: APIRequestContext = await newApiContext()
  try {
    const headers = { Authorization: `Bearer ${token}` }
    const created = await api.post(`/api/v1/projects/${projectId}/construction-records`, {
      headers,
      data: {
        record_code: `CR-${Date.now().toString(36).toUpperCase()}`,
        record_date: new Date().toISOString().slice(0, 10),
        content: `E2E 综合布线施工记录 ${tenantId}`,
        construction_location: '3层走廊桥架',
        work_quantity: '120',
        quantity_unit: '米',
        personnel_summary: '施工班组 4 人',
        task_id: taskId,
        progress: 100,
      },
    })
    expect(created.status()).toBe(201)
    const record = (await created.json()) as { id: string; status: string }
    const submitted = await api.post(`/api/v1/construction-records/${record.id}/submit`, {
      headers,
      data: { to_status: 'submitted', version: 1 },
    })
    expect(submitted.status()).toBe(200)
    const confirmed = await api.post(`/api/v1/construction-records/${record.id}/confirm`, {
      headers,
      data: { to_status: 'confirmed', reason: 'E2E 确认施工完成', version: 2 },
    })
    expect(confirmed.status()).toBe(200)
    const body = (await confirmed.json()) as { id: string; status: string }
    expect(body.status).toBe('confirmed')
    return body
  } finally {
    await api.dispose()
  }
}


/**
 * Click a project-detail tab and wait until Ant Design marks it selected.
 * v0.9.0 adds tabs to the strip so some entries live behind the overflow
 * control; the first click on an off-screen entry only triggers the strip
 * scroll, so retry until it is actually selected.
 */
async function selectTab(page: Page, name: string): Promise<void> {
  const tab = page.getByRole('tab', { name })
  await expect(async () => {
    await tab.click()
    await expect(tab).toHaveAttribute('aria-selected', 'true', { timeout: 1500 })
  }).toPass({ timeout: 15_000 })
}

test.describe('v0.2.0 core business workflow', () => {
  test('closed loop: project -> manager -> milestone -> task -> issue -> complete -> archive -> audit + isolation', async ({ page }) => {
    const owner = await createTenantUser({ label: 'core', fullName: 'Owner Li' })
    const member = await inviteTenantMember(owner.token, owner.tenantId, {
      label: 'Worker Wang',
      roleCodes: ['member'],
    })
    // A login-capable cross-tenant user to prove isolation.
    const stranger = await createTenantUser({ label: 'stranger', tenantName: 'Stranger Tenant' })

    const ts = Date.now().toString(36)
    const projectCode = `PRJ-${ts}`
    const projectName = `核心闭环 ${ts}`
    const projectNo = `XE-${ts}`

    // ---- 1. Enterprise admin logs in. ----
    await login(page, owner.email, owner.password)

    // ---- 2. Create the project through the UI. ----
    await page.goto('/projects')
    await page.getByRole('button', { name: '新建项目' }).first().click()
    const createModal = page.getByRole('dialog', { name: '新建项目' })
    await expect(createModal).toBeVisible()
    const createResponse = page.waitForResponse(
      (res) => res.url().endsWith('/api/v1/projects') && res.request().method() === 'POST',
    )
    await createModal.getByLabel('项目名称').fill(projectName)
    await createModal.getByLabel('项目编号').fill(projectCode)
    await createModal.getByLabel('业务编号').fill(projectNo)
    await createModal.getByRole('button', { name: '创建项目' }).click()
    const created = await createResponse
    expect(created.status()).toBe(201)
    const createdBody = (await created.json()) as { id: string; status: string }
    // New projects enter the draft state by domain service policy.
    expect(createdBody.status).toBe('draft')
    await page.waitForURL(`**/projects/${createdBody.id}`)
    await expect(page.getByRole('heading', { level: 3 })).toContainText(projectName)

    // ---- 3. Add a project manager (participant, role manager) through the UI. ----
    await page.getByRole('tab', { name: /^团队/ }).click()
    await page.getByRole('button', { name: '添加参与人' }).click()
    const participantModal = page.getByRole('dialog', { name: '添加项目参与人' })
    await expect(participantModal).toBeVisible()
    await pickTenantMember(page, 'user_id', { label: 'Worker Wang', email: member.email })
    // The role select already has a selection item ("普通成员") that intercepts
    // pointer events over the input, so open it via the .ant-select-selector.
    await participantModal.locator('.ant-select:has(#role) .ant-select-selector').click()
    await page.getByText('项目负责人').last().click()
    const participantResponse = page.waitForResponse(
      (res) => res.url().endsWith('/participants') && res.request().method() === 'POST',
    )
    await participantModal.getByRole('button', { name: '添加' }).click()
    const added = await participantResponse
    expect(added.status()).toBe(201)
    const addedBody = (await added.json()) as { role: string }
    expect(addedBody.role).toBe('manager')

    // ---- 4. Create a milestone through the UI. ----
    await selectTab(page, '里程碑')
    await page.getByRole('button', { name: '新建里程碑' }).click()
    const msModal = page.getByRole('dialog', { name: '新建里程碑' })
    await expect(msModal).toBeVisible()
    await msModal.getByLabel('名称').fill('主体结构封顶')
    await msModal.getByLabel('编号').fill('MS-001')
    const msResponse = page.waitForResponse(
      (res) => res.url().endsWith('/milestones') && res.request().method() === 'POST',
    )
    await msModal.getByRole('button', { name: '创建' }).click()
    expect((await msResponse).status()).toBe(201)

    // ---- 5. Create and assign a task through the UI. ----
    await selectTab(page, '任务')
    await page.getByRole('button', { name: '新建任务' }).click()
    const taskModal = page.getByRole('dialog', { name: '新建任务' })
    await expect(taskModal).toBeVisible()
    await taskModal.getByLabel('任务名称').fill('综合布线施工')
    await taskModal.getByLabel('编号').fill('T-001')
    await pickTenantMember(page, 'assignee_user_id', { label: 'Worker Wang', email: member.email })
    const taskResponse = page.waitForResponse(
      (res) => res.url().endsWith('/tasks') && res.request().method() === 'POST',
    )
    await taskModal.getByRole('button', { name: '创建' }).click()
    const taskCreated = await taskResponse
    expect(taskCreated.status()).toBe(201)
    const taskBody = (await taskCreated.json()) as { id: string; status: string; assignee_user_id: string | null }
    expect(taskBody.status).toBe('todo')
    expect(taskBody.assignee_user_id).toBe(member.userId)

    // ---- 6. Update task progress: todo -> in_progress -> completed. ----
    // v0.4.0: completion requires confirmed construction-record evidence.
    // 6a. todo -> in_progress through the quick transition dialog.
    await page.getByRole('button', { name: '变更状态' }).click()
    let taskDialog = page.getByRole('dialog', { name: '变更任务状态' })
    await expect(taskDialog).toBeVisible()
    await taskDialog.getByRole('combobox').click()
    await page.getByText('进行中').last().click()
    let taskTransition = page.waitForResponse(
      (res) => res.url().includes(`/tasks/${taskBody.id}/transition`) && res.request().method() === 'POST',
    )
    await taskDialog.getByRole('button', { name: '确认' }).click()
    expect((await taskTransition).status()).toBe(200)

    // 6b. Create + submit + confirm a construction record via the API, so the
    // reviewer approval has real completion evidence behind it.
    const record = await createConfirmedRecord(owner.token, owner.tenantId, createdBody.id, taskBody.id)

    // 6c. Completion flows through submit-for-review -> approve (not the direct
    // transition dialog). The admin (owner token holder) has construction.task.review.
    await page.getByRole('button', { name: '提交审核' }).click()
    const submitResponse = page.waitForResponse(
      (res) => res.url().includes(`/tasks/${taskBody.id}/submit`) && res.request().method() === 'POST',
    )
    expect((await submitResponse).status()).toBe(200)

    await page.getByRole('button', { name: '审核通过' }).click()
    const approveResponse = page.waitForResponse(
      (res) => res.url().includes(`/tasks/${taskBody.id}/review/approve`) && res.request().method() === 'POST',
    )
    expect((await approveResponse).status()).toBe(200)

    // ---- 7. Register an issue through the UI. ----
    await selectTab(page, '问题风险')
    await page.getByRole('button', { name: '登记问题' }).click()
    const issueModal = page.getByRole('dialog', { name: '登记问题' })
    await expect(issueModal).toBeVisible()
    await issueModal.getByLabel('标题').fill('现场弱电管线与图纸不符')
    await issueModal.getByLabel('编号').fill('IS-001')
    // v0.4.0: type defaults to 风险 (legacy state machine) — quality issues flow
    // through the dedicated 质量闭环 tab with its own lifecycle.
    const issueResponse = page.waitForResponse(
      (res) => res.url().endsWith('/issues') && res.request().method() === 'POST',
    )
    await issueModal.getByRole('button', { name: '登记' }).click()
    const issueCreated = await issueResponse
    expect(issueCreated.status()).toBe(201)
    const issueBody = (await issueCreated.json()) as { id: string; status: string; kind: string }
    expect(issueBody.status).toBe('open')
    expect(issueBody.kind).toBe('risk')

    // ---- 8. Remediate and close the issue: open -> in_progress -> resolved -> closed. ----
    for (const label of ['处理中', '已解决', '已关闭']) {
      await page.getByRole('button', { name: '变更状态' }).click()
      const issueDialog = page.getByRole('dialog', { name: '变更问题状态' })
      await expect(issueDialog).toBeVisible()
      await issueDialog.getByRole('combobox').click()
      await page.getByText(label).last().click()
      const issueTransition = page.waitForResponse(
        (res) => res.url().includes(`/issues/${issueBody.id}/transition`) && res.request().method() === 'POST',
      )
      await issueDialog.getByRole('button', { name: '确认' }).click()
      expect((await issueTransition).status()).toBe(200)
    }

    // ---- 9. Lifecycle: planned -> active -> completed -> archived (UI). ----
    await selectTab(page, '概览')
    await transitionTo(page, '已计划', 'planned')
    await transitionTo(page, '进行中', 'active')
    await transitionTo(page, '已完成', 'completed')
    await transitionTo(page, '已归档', 'archived', 'v0.2.0 E2E 归档验证')

    // ---- 10. Status history reflects the lifecycle (rendered from the real API). ----
    await selectTab(page, '操作历史')
    await expect(page.getByText('已归档').first()).toBeVisible()
    await expect(page.getByText('已计划').first()).toBeVisible()

    // ---- 11. Audit trail contains the closed-loop actions. ----
    await page.goto('/settings/audit')
    await expect(page.getByRole('table')).toBeVisible()
    for (const action of [
      'project.create',
      'project.participant.add',
      'project.milestone.create',
      'task.create',
      'task.status.change',
      'issue.create',
      'issue.status.change',
      'project.archive',
    ]) {
      const filterResponse = page.waitForResponse(
        (res) => res.url().includes('/api/v1/audit') && res.url().includes(`action=${action}`),
      )
      await page.getByPlaceholder('例如 project.create').fill(action)
      await page.getByRole('button', { name: '查询' }).click()
      const filtered = await filterResponse
      expect(filtered.status()).toBe(200)
      const payload = (await filtered.json()) as { items: Array<{ action: string }> }
      expect(payload.items.some((e) => e.action === action)).toBe(true)
      await page.getByRole('button', { name: '重置筛选' }).click()
    }

    // ---- 12/13. Cross-tenant access is denied (404, no data leak). ----
    const api = await newApiContext()
    try {
      const projectProbe = await api.get(`/api/v1/projects/${createdBody.id}`, {
        headers: { Authorization: `Bearer ${stranger.token}` },
      })
      expect(projectProbe.status()).toBe(404)
      expect(await projectProbe.text()).not.toContain(projectName)
      const taskProbe = await api.get(`/api/v1/tasks/${taskBody.id}`, {
        headers: { Authorization: `Bearer ${stranger.token}` },
      })
      expect(taskProbe.status()).toBe(404)
      const issueProbe = await api.get(`/api/v1/issues/${issueBody.id}`, {
        headers: { Authorization: `Bearer ${stranger.token}` },
      })
      expect(issueProbe.status()).toBe(404)
      const list = await api.get('/api/v1/projects?page_size=100', {
        headers: { Authorization: `Bearer ${stranger.token}` },
      })
      const projects = (await list.json()) as { items: Array<{ id: string }> }
      expect(projects.items.some((p) => p.id === createdBody.id)).toBe(false)
    } finally {
      await api.dispose()
    }

    // ---- 14. Archived is terminal: reopening to active is refused (422). ----
    const reopen = await newApiContext()
    try {
      const reopenRes = await reopen.post(`/api/v1/projects/${createdBody.id}/transition`, {
        headers: { Authorization: `Bearer ${owner.token}` },
        data: { to_status: 'active' },
      })
      expect(reopenRes.status()).toBe(422)
      const err = await readError(reopenRes)
      expect(err.code).toBe('validation_error')
    } finally {
      await reopen.dispose()
    }
  })
})
