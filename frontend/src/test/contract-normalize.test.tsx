import { describe, expect, it } from 'vitest'
import { normalizeAuthMe, normalizeProjectMember } from '../api/normalize'

describe('backend contract normalization', () => {
  it('maps the flat /auth/me response and supplies tenant switcher options', () => {
    const me = normalizeAuthMe(
      {
        user_id: '11111111-1111-4111-8111-111111111111',
        email: 'admin@example.com',
        full_name: '管理员',
        tenant_id: '22222222-2222-4222-8222-222222222222',
        tenant_code: 'demo',
        tenant_name: '示例租户',
        membership_id: '33333333-3333-4333-8333-333333333333',
        roles: ['tenant_admin'],
        permissions: ['project.read', 'org.read', 'audit.read'],
      },
      [
        {
          id: '22222222-2222-4222-8222-222222222222',
          code: 'demo',
          name: '示例租户',
          status: 'active',
        },
      ],
    )

    expect(me.user.id).toBe('11111111-1111-4111-8111-111111111111')
    expect(me.user.full_name).toBe('管理员')
    expect(me.tenant?.name).toBe('示例租户')
    expect(me.membership?.id).toBe('33333333-3333-4333-8333-333333333333')
    expect(me.memberships).toHaveLength(1)
    expect(me.permissions).toContain('project.read')
    expect(me.roles).toEqual(['tenant_admin'])
  })

  it('maps flat project member rows and role codes', () => {
    const member = normalizeProjectMember({
      id: '44444444-4444-4444-8444-444444444444',
      project_id: '55555555-5555-4555-8555-555555555555',
      user_id: '11111111-1111-4111-8111-111111111111',
      email: 'member@example.com',
      full_name: '项目成员',
      status: 'active',
      roles: ['project_manager'],
    })

    expect(member?.user?.email).toBe('member@example.com')
    expect(member?.roles[0]?.code).toBe('project_manager')
  })
})
