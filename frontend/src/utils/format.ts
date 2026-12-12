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
  active: { label: '进行中', color: 'green' },
  paused: { label: '已暂停', color: 'orange' },
  completed: { label: '已完成', color: 'blue' },
  archived: { label: '已归档', color: 'default' },
  cancelled: { label: '已取消', color: 'default' },
}

export function projectStatus(status: string): { label: string; color: string } {
  return PROJECT_STATUS[status] ?? { label: status || '未知', color: 'default' }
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
}

export function permissionLabel(code: string, fallback?: string | null): string {
  return PERMISSION_LABELS[code] ?? fallback ?? code
}
