import { useMemo, useState, type ReactNode } from 'react'
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  AccountBookOutlined,
  AppstoreOutlined,
  AuditOutlined,
  FolderOpenOutlined,
  BankOutlined,
  DashboardOutlined,
  FileTextOutlined,
  FundOutlined,
  LogoutOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  ProjectOutlined,
  SafetyCertificateOutlined,
  TeamOutlined,
  UserOutlined,
  WalletOutlined,
} from '@ant-design/icons'
import {
  App,
  Avatar,
  Button,
  Dropdown,
  Layout,
  Menu,
  Select,
  Space,
  Tag,
  Tooltip,
  Typography,
  type MenuProps,
} from 'antd'
import { useAuth } from '../auth/AuthContext'
import { errorMessage, isApiError } from '../api/client'

const { Header, Sider, Content } = Layout

interface NavigationItem {
  key: string
  label: string
  icon: ReactNode
  permission?: string
}

const NAVIGATION: NavigationItem[] = [
  { key: '/dashboard', label: '工作台', icon: <DashboardOutlined /> },
  {
    key: '/enterprise-workbench',
    label: '经营工作台',
    icon: <FundOutlined />,
    permission: 'business.read',
  },
  { key: '/tenants', label: '我的租户', icon: <BankOutlined /> },
  {
    key: '/organizations',
    label: '组织架构',
    icon: <AppstoreOutlined />,
    permission: 'org.read',
  },
  {
    key: '/organizations/members',
    label: '企业成员',
    icon: <TeamOutlined />,
    permission: 'organization.member.read',
  },
  {
    key: '/projects',
    label: '项目管理',
    icon: <ProjectOutlined />,
    permission: 'project.read',
  },
  {
    key: '/contracts',
    label: '合同管理',
    icon: <FileTextOutlined />,
    permission: 'contract.read',
  },
  {
    key: '/receivables',
    label: '收款管理',
    icon: <WalletOutlined />,
    permission: 'payment.read',
  },
  {
    key: '/costs',
    label: '成本管理',
    icon: <AccountBookOutlined />,
    permission: 'cost.read',
  },

  {
    key: '/documents',
    label: '文档中心',
    icon: <FolderOpenOutlined />,
    permission: 'document.read',
  },
  {
    key: '/settings/roles',
    label: '角色与权限',
    icon: <SafetyCertificateOutlined />,
    permission: 'role.read',
  },
  {
    key: '/settings/audit',
    label: '审计日志',
    icon: <AuditOutlined />,
    permission: 'audit.read',
  },
]

function selectedKey(pathname: string): string {
  if (pathname.startsWith('/enterprise-workbench')) return '/enterprise-workbench'
  if (pathname.startsWith('/contracts')) return '/contracts'
  if (pathname.startsWith('/receivables')) return '/receivables'
  if (pathname.startsWith('/costs')) return '/costs'
  if (pathname.startsWith('/projects')) return '/projects'
  if (pathname.startsWith('/organizations/members')) return '/organizations/members'
  if (pathname.startsWith('/organizations')) return '/organizations'
  if (pathname.startsWith('/settings/roles')) return '/settings/roles'
  if (pathname.startsWith('/settings/audit')) return '/settings/audit'
  if (pathname.startsWith('/documents')) return '/documents'
  if (pathname.startsWith('/tenants')) return '/tenants'
  return '/dashboard'
}

export function AppShell() {
  const { user, tenant, memberships, switchTenant, logout, hasPermission } = useAuth()
  const { message } = App.useApp()
  const navigate = useNavigate()
  const location = useLocation()
  const [collapsed, setCollapsed] = useState(false)
  const [switching, setSwitching] = useState(false)

  /**
   * Menu hiding is a UI convenience only. The backend enforces RBAC on every
   * endpoint; a user can still call the API directly and will receive 403.
   * Never treat a hidden menu item as an authorization control.
   */
  const menuItems = useMemo<MenuProps['items']>(
    () =>
      NAVIGATION.filter((item) => !item.permission || hasPermission(item.permission)).map(
        (item) => ({
          key: item.key,
          icon: item.icon,
          label: <Link to={item.key}>{item.label}</Link>,
        }),
      ),
    [hasPermission],
  )

  const handleSwitchTenant = async (tenantId: string) => {
    if (tenantId === tenant?.id) return
    setSwitching(true)
    try {
      await switchTenant(tenantId)
      message.success('已切换租户')
      navigate('/dashboard')
    } catch (error) {
      if (isApiError(error) && error.isNotFound) {
        message.warning('后端尚未提供租户切换接口；当前仍使用原租户会话。')
      } else {
        message.error(errorMessage(error, '切换租户失败'))
      }
    } finally {
      setSwitching(false)
    }
  }

  const handleLogout = async () => {
    await logout()
    navigate('/login', { replace: true })
  }

  const userMenu: MenuProps = {
    items: [
      {
        key: 'identity',
        disabled: true,
        label: (
          <div>
            <div>{user?.full_name}</div>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {user?.email}
            </Typography.Text>
          </div>
        ),
      },
      { type: 'divider' },
      { key: 'logout', icon: <LogoutOutlined />, label: '退出登录' },
    ],
    onClick: ({ key }) => {
      if (key === 'logout') {
        void handleLogout()
      }
    },
  }

  const initials = (user?.full_name || user?.email || '?').slice(0, 1).toUpperCase()

  return (
    <Layout className="app-layout">
      <a className="skip-link" href="#main-content">
        跳到主要内容
      </a>
      <Sider
        collapsible
        collapsed={collapsed}
        collapsedWidth={0}
        trigger={null}
        breakpoint="lg"
        onBreakpoint={(broken) => setCollapsed(broken)}
        width={232}
        className="app-sider"
      >
        <div className="brand">
          <div className="brand__mark" aria-hidden="true">
            筑
          </div>
          {!collapsed ? (
            <div>
              <div className="brand__name">筑序</div>
              <div className="brand__sub">项目管理平台</div>
            </div>
          ) : null}
        </div>
        <nav aria-label="主导航">
          <Menu
            theme="dark"
            mode="inline"
            selectedKeys={[selectedKey(location.pathname)]}
            items={menuItems}
          />
        </nav>
        {!collapsed ? (
          <div className="sider-footer">
            <TeamOutlined /> 多租户协作 · v{typeof __APP_VERSION__ !== 'undefined' ? __APP_VERSION__ : 'dev'}
          </div>
        ) : null}
      </Sider>
      <Layout>
        <Header className="app-header">
          <Space size="middle" align="center">
            <Button
              type="text"
              icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
              onClick={() => setCollapsed((value) => !value)}
              aria-label={collapsed ? '展开导航菜单' : '收起导航菜单'}
              aria-expanded={!collapsed}
            />
            <div className="tenant-switcher">
              <Typography.Text type="secondary" className="tenant-switcher__label">
                当前租户
              </Typography.Text>
              {memberships.length > 1 ? (
                <Select
                  aria-label="切换租户"
                  value={tenant?.id}
                  loading={switching}
                  onChange={(value: string) => void handleSwitchTenant(value)}
                  style={{ minWidth: 180 }}
                  options={memberships
                    .filter((item) => item.tenant)
                    .map((item) => ({
                      value: item.tenant?.id ?? item.tenant_id,
                      label: item.tenant?.name ?? item.tenant_id,
                    }))}
                />
              ) : (
                <Tag color="blue" className="tenant-tag">
                  {tenant?.name ?? '未选择租户'}
                </Tag>
              )}
            </div>
          </Space>
          <Space size="middle" align="center">
            {tenant ? (
              <Tooltip title={`租户代码：${tenant.code}`}>
                <Tag className="tenant-code-tag">{tenant.code}</Tag>
              </Tooltip>
            ) : null}
            <Dropdown menu={userMenu} trigger={['click']} placement="bottomRight">
              <Button type="text" className="user-button" aria-label="打开用户菜单">
                <Avatar size="small" icon={!initials ? <UserOutlined /> : undefined}>
                  {initials}
                </Avatar>
                <span className="user-button__name">{user?.full_name}</span>
              </Button>
            </Dropdown>
          </Space>
        </Header>
        <Content id="main-content" className="app-content" tabIndex={-1}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  )
}
