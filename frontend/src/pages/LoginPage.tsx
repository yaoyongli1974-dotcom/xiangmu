import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Alert, Button, Card, Form, Input, Typography } from 'antd'
import { LockOutlined, MailOutlined, SafetyCertificateOutlined } from '@ant-design/icons'
import { ApiError, errorMessage } from '../api/client'
import type { LoginInput } from '../api/types'
import { useAuth } from '../auth/AuthContext'

interface LocationState {
  from?: string
}

export function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [form] = Form.useForm<LoginInput>()
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const state = location.state as LocationState | null
  const from = state?.from && state.from.startsWith('/') ? state.from : '/dashboard'

  const handleSubmit = async (values: LoginInput) => {
    setSubmitting(true)
    setError(null)
    try {
      await login({ email: values.email.trim(), password: values.password })
      navigate(from, { replace: true })
    } catch (submitError) {
      setError(submitError)
    } finally {
      setSubmitting(false)
    }
  }

  const lockout = error instanceof ApiError && error.isLockout
  const requestId = error instanceof ApiError ? error.requestId : null
  const retryAfterSeconds =
    error instanceof ApiError &&
    typeof error.details === 'object' &&
    error.details !== null &&
    'retry_after_seconds' in error.details &&
    typeof error.details.retry_after_seconds === 'number'
      ? error.details.retry_after_seconds
      : null

  return (
    <div className="login-page">
      <section className="login-intro" aria-label="平台介绍">
        <div className="login-intro__brand">
          <span className="login-intro__mark" aria-hidden="true">
            筑
          </span>
          <span>筑序</span>
        </div>
        <Typography.Title level={1} className="login-intro__title">
          让项目交付
          <br />
          有序、可追溯。
        </Typography.Title>
        <Typography.Paragraph className="login-intro__text">
          多租户项目协作、组织与成员管理、细粒度权限与不可篡改的审计记录，
          都在同一个工作台内完成。
        </Typography.Paragraph>
        <ul className="login-intro__features">
          <li>
            <SafetyCertificateOutlined /> 租户隔离与权限双重防线
          </li>
          <li>
            <SafetyCertificateOutlined /> 项目成员与角色清晰可控
          </li>
          <li>
            <SafetyCertificateOutlined /> 关键操作全程留痕
          </li>
        </ul>
      </section>
      <section className="login-panel" aria-label="登录">
        <Card className="login-card" bordered={false}>
          <Typography.Title level={2} style={{ marginBottom: 4 }}>
            登录筑序
          </Typography.Title>
          <Typography.Paragraph type="secondary">
            使用您的企业邮箱和密码继续。
          </Typography.Paragraph>

          {error ? (
            lockout ? (
              <Alert
                className="login-alert"
                type="warning"
                showIcon
                message="登录尝试受限"
                description={
                  <>
                    <div>
                      登录尝试过多，账号或来源地址已被临时锁定，
                      {retryAfterSeconds
                        ? `请在约 ${retryAfterSeconds} 秒后重试。`
                        : '请稍后重试。'}
                    </div>
                    <div>服务端返回：{errorMessage(error)}</div>
                    {requestId ? (
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        请求编号：{requestId}
                      </Typography.Text>
                    ) : null}
                  </>
                }
              />
            ) : (
              <Alert
                className="login-alert"
                type="error"
                showIcon
                message="登录失败"
                description={
                  <>
                    {errorMessage(error)}
                    {requestId ? (
                      <div>
                        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                          请求编号：{requestId}
                        </Typography.Text>
                      </div>
                    ) : null}
                  </>
                }
              />
            )
          ) : null}

          <Form<LoginInput>
            form={form}
            layout="vertical"
            requiredMark={false}
            onFinish={(values) => void handleSubmit(values)}
            autoComplete="on"
          >
            <Form.Item
              label="邮箱"
              name="email"
              rules={[
                { required: true, message: '请输入邮箱' },
                { type: 'email', message: '请输入有效的邮箱地址' },
              ]}
            >
              <Input
                size="large"
                prefix={<MailOutlined />}
                placeholder="name@company.com"
                autoComplete="username"
                inputMode="email"
                aria-label="邮箱"
              />
            </Form.Item>
            <Form.Item
              label="密码"
              name="password"
              rules={[{ required: true, message: '请输入密码' }]}
            >
              <Input.Password
                size="large"
                prefix={<LockOutlined />}
                placeholder="请输入密码"
                autoComplete="current-password"
                aria-label="密码"
              />
            </Form.Item>
            <Button
              type="primary"
              htmlType="submit"
              size="large"
              block
              loading={submitting}
            >
              {submitting ? '正在登录…' : '登录'}
            </Button>
          </Form>
          <Typography.Paragraph type="secondary" className="login-help">
            无法登录？请联系本租户管理员重置密码。系统不会通过邮件或电话索要密码。
          </Typography.Paragraph>
        </Card>
      </section>
    </div>
  )
}
