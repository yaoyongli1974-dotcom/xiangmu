import dayjs from 'dayjs'

export function formatDate(value?: string | null): string {
  if (!value) return '—'
  return dayjs(value).isValid() ? dayjs(value).format('YYYY-MM-DD') : value
}

export function formatDateTime(value?: string | null): string {
  if (!value) return '—'
  return dayjs(value).isValid() ? dayjs(value).format('YYYY-MM-DD HH:mm:ss') : value
}

const PROJECT_STATUS: Record<string, { label: string; color: string }> = {
  draft: { label: '草稿', color: 'default' },
  planned: { label: '已计划', color: 'cyan' },
  active: { label: '进行中', color: 'green' },
  suspended: { label: '已暂停', color: 'orange' },
  completed: { label: '已完成', color: 'blue' },
  archived: { label: '已归档', color: 'default' },
  cancelled: { label: '已取消', color: 'red' },
}

export function projectStatus(status: string): { label: string; color: string } {
  return PROJECT_STATUS[status] ?? { label: status || '未知', color: 'default' }
}

const TASK_STATUS: Record<string, { label: string; color: string }> = {
  todo: { label: '待处理', color: 'default' },
  in_progress: { label: '进行中', color: 'processing' },
  blocked: { label: '受阻', color: 'red' },
  completed: { label: '已完成', color: 'green' },
  cancelled: { label: '已取消', color: 'default' },
}

export function taskStatus(status: string): { label: string; color: string } {
  return TASK_STATUS[status] ?? { label: status || '未知', color: 'default' }
}

const TASK_PRIORITY: Record<string, { label: string; color: string }> = {
  high: { label: '高', color: 'red' },
  medium: { label: '中', color: 'gold' },
  low: { label: '低', color: 'default' },
}

export function taskPriority(priority: string): { label: string; color: string } {
  return TASK_PRIORITY[priority] ?? { label: priority || '—', color: 'default' }
}

const ISSUE_STATUS: Record<string, { label: string; color: string }> = {
  open: { label: '待整改', color: 'red' },
  in_progress: { label: '处理中', color: 'processing' },
  resolved: { label: '已解决', color: 'gold' },
  closed: { label: '已关闭', color: 'green' },
  assigned: { label: '已指派', color: 'orange' },
  rectifying: { label: '整改中', color: 'processing' },
  submitted_for_reinspection: { label: '待复检', color: 'gold' },
  rejected: { label: '复检退回', color: 'volcano' },
  accepted: { label: '复检通过', color: 'cyan' },
}

export function issueStatus(status: string): { label: string; color: string } {
  return ISSUE_STATUS[status] ?? { label: status || '未知', color: 'default' }
}

const ISSUE_SEVERITY: Record<string, { label: string; color: string }> = {
  critical: { label: '致命', color: 'red' },
  high: { label: '高', color: 'orange' },
  medium: { label: '中', color: 'gold' },
  low: { label: '低', color: 'default' },
}

export function issueSeverity(severity: string): { label: string; color: string } {
  return ISSUE_SEVERITY[severity] ?? { label: severity || '—', color: 'default' }
}

const ISSUE_TYPE: Record<string, string> = {
  construction: '施工问题',
  installation: '安装问题',
  equipment: '设备问题',
  document: '资料问题',
  other: '其他',
}

export function issueTypeLabel(issueType: string): string {
  return ISSUE_TYPE[issueType] ?? issueType
}

const RECORD_STATUS: Record<string, { label: string; color: string }> = {
  recorded: { label: '已记录', color: 'default' },
  in_progress: { label: '施工中', color: 'processing' },
  completed: { label: '已完成', color: 'green' },
  cancelled: { label: '已取消', color: 'default' },
  draft: { label: '草稿', color: 'default' },
  submitted: { label: '待确认', color: 'gold' },
  confirmed: { label: '已确认', color: 'green' },
  rejected: { label: '已退回', color: 'volcano' },
}

export function recordStatus(status: string): { label: string; color: string } {
  return RECORD_STATUS[status] ?? { label: status || '未知', color: 'default' }
}

const EVIDENCE_KIND: Record<string, string> = {
  site_photo: '现场照片',
  before_photo: '整改前照片',
  after_photo: '整改后照片',
  reinspection_photo: '复检照片',
  acceptance_doc: '验收附件',
  other: '其他证据',
}

export function evidenceKindLabel(kind: string): string {
  return EVIDENCE_KIND[kind] ?? kind
}

const ISSUE_KIND: Record<string, string> = {
  issue: '问题',
  risk: '风险',
}

export function issueKind(kind: string): string {
  return ISSUE_KIND[kind] ?? kind
}

const PARTICIPANT_ROLE: Record<string, string> = {
  manager: '项目负责人',
  tech: '技术负责人',
  construction: '施工负责人',
  safety: '安全负责人',
  quality: '质量负责人',
  document: '资料负责人',
  member: '普通成员',
  viewer: '只读参与',
}

export function participantRoleLabel(role: string): string {
  return PARTICIPANT_ROLE[role] ?? role
}

const MILESTONE_STATUS: Record<string, { label: string; color: string }> = {
  pending: { label: '待开始', color: 'default' },
  in_progress: { label: '进行中', color: 'processing' },
  completed: { label: '已完成', color: 'green' },
  delayed: { label: '已延期', color: 'red' },
}

export function milestoneStatus(status: string): { label: string; color: string } {
  return MILESTONE_STATUS[status] ?? { label: status || '—', color: 'default' }
}

const ROLE_SCOPE: Record<string, string> = {
  tenant: '租户',
  project: '项目',
}

const BUILTIN_ROLE_LABELS: Record<string, string> = {
  tenant_owner: '租户所有者',
  tenant_admin: '租户管理员',
  project_manager: '项目经理',
  member: '成员',
  viewer: '只读成员',
}

export function roleLabel(code: string, fallback?: string | null): string {
  return BUILTIN_ROLE_LABELS[code] ?? fallback ?? code
}

export function roleScopeLabel(scope: string): string {
  return ROLE_SCOPE[scope] ?? scope
}

export function permissionResource(code: string): string {
  return code.split(/[.:]/)[0] ?? '其他'
}

const PERMISSION_LABELS: Record<string, string> = {
  'tenant.read': '查看租户',
  'tenant.update': '修改租户',
  'tenant.member.read': '查看租户成员',
  'tenant.member.invite': '邀请租户成员',
  'tenant.member.update': '管理租户成员',
  'org.read': '查看组织架构',
  'org.manage': '管理组织架构',
  'project.read': '查看项目',
  'project.create': '创建项目',
  'project.update': '修改项目',
  'project.archive': '归档项目',
  'project.delete': '删除项目',
  'project.member.read': '查看项目成员',
  'project.member.manage': '管理项目成员',
  'role.read': '查看角色',
  'role.manage': '管理角色',
  'permission.read': '查看权限目录',
  'audit.read': '查看审计日志',
  'document.read': '查看文档',
  'document.upload': '上传文档',
  'document.download': '下载文档',
  'document.delete': '删除文档',
  'organization.member.read': '查看企业成员',
  'organization.member.manage': '管理企业成员',
  'organization.position.manage': '管理岗位',
  'project.milestone.manage': '管理项目里程碑',
  'project.lifecycle.manage': '管理项目生命周期',
  'project.participant.read': '查看项目参与人',
  'project.participant.manage': '管理项目参与人',
  'project.task.read': '查看任务',
  'project.task.manage': '管理任务',
  'project.issue.read': '查看问题',
  'project.issue.manage': '管理问题',
  'workbench.read': '查看工作台统计',
  'engineering.system.read': '查看工程系统',
  'engineering.system.manage': '管理工程系统',
  'equipment.read': '查看设备',
  'equipment.manage': '管理设备',
  'equipment.import': '导入设备',
  'equipment.point.read': '查看点位',
  'equipment.point.manage': '管理点位',
  'equipment.point.import': '导入点位',
  'construction.record.read': '查看施工记录',
  'construction.record.manage': '管理施工记录',
  'construction.task.review': '施工任务审核',
  'construction.record.confirm': '施工记录确认',
  'quality.issue.assign': '指派整改责任人',
  'quality.issue.rectify': '提交整改',
  'quality.issue.reinspect': '质量复检',
  'quality.issue.accept': '质量验收',
  'quality.issue.reopen': '重新打开质量问题',
  'evidence.read': '查看施工证据',
  'evidence.manage': '管理施工证据',
}

export function permissionLabel(code: string, fallback?: string | null): string {
  return PERMISSION_LABELS[code] ?? fallback ?? code
}

// ---- v0.3.0 engineering / equipment labels ----
const EQUIPMENT_STATUS: Record<string, { label: string; color: string }> = {
  planned: { label: '计划中', color: 'default' },
  ordered: { label: '已下单', color: 'cyan' },
  delivered: { label: '已到货', color: 'blue' },
  installed: { label: '已安装', color: 'green' },
  accepted: { label: '已验收', color: 'gold' },
}

export function equipmentStatus(status: string): { label: string; color: string } {
  return EQUIPMENT_STATUS[status] ?? { label: status || '未知', color: 'default' }
}

const EQUIPMENT_CATEGORY: Record<string, string> = {
  material: '材料',
  equipment: '设备',
  main_material: '主材',
  auxiliary: '辅材',
  finished: '成品',
}

export function equipmentCategoryLabel(category: string): string {
  return EQUIPMENT_CATEGORY[category] ?? category
}

const POINT_STATUS: Record<string, { label: string; color: string }> = {
  open: { label: '未开始', color: 'default' },
  in_progress: { label: '施工中', color: 'processing' },
  installed: { label: '已安装', color: 'green' },
  tested: { label: '已测试', color: 'gold' },
}

export function pointStatus(status: string): { label: string; color: string } {
  return POINT_STATUS[status] ?? { label: status || '未知', color: 'default' }
}

const RECORD_TYPE: Record<string, string> = {
  install: '安装',
  positioning: '定位',
  wiring: '布线',
  test: '测试',
}

export function recordTypeLabel(recordType: string): string {
  return RECORD_TYPE[recordType] ?? recordType
}

// ---- v0.5.0 工程量 / WBS labels ----
const QUANTITY_STATUS: Record<string, { label: string; color: string }> = {
  planned: { label: '计划', color: 'default' },
  approved: { label: '已批准', color: 'green' },
  archived: { label: '已归档', color: 'default' },
}

export function quantityStatus(status: string): { label: string; color: string } {
  return QUANTITY_STATUS[status] ?? { label: status || '未知', color: 'default' }
}

const QUANTITY_PROGRESS_STATUS: Record<string, { label: string; color: string }> = {
  declared: { label: '已申报', color: 'gold' },
  confirmed: { label: '已确认', color: 'green' },
  rejected: { label: '已退回', color: 'volcano' },
  cancelled: { label: '已撤销', color: 'default' },
}

export function quantityProgressStatus(status: string): { label: string; color: string } {
  return QUANTITY_PROGRESS_STATUS[status] ?? { label: status || '未知', color: 'default' }
}

const WBS_NODE_TYPE: Record<string, string> = {
  phase: '阶段',
  building: '单体/楼栋',
  floor: '楼层',
  area: '区域',
  work_package: '工作包',
  other: '其他',
}

export function wbsNodeTypeLabel(nodeType: string): string {
  return WBS_NODE_TYPE[nodeType] ?? nodeType
}

// ---- v0.7.0 位置层级 labels ----
const LOCATION_TYPE: Record<string, string> = {
  building: '楼栋',
  floor: '楼层',
  area: '区域',
  room: '房间',
  equipment_room: '设备机房',
  outdoor: '室外',
  other: '其他',
}

export function locationTypeLabel(locationType: string): string {
  return LOCATION_TYPE[locationType] ?? locationType
}
