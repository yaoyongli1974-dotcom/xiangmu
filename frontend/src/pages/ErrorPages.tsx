import { Button, Result, Space } from 'antd'
import { useNavigate } from 'react-router-dom'

export function ForbiddenPage() {
  const navigate = useNavigate()
  return (
    <Result
      status="403"
      title="403 · 无权访问"
      subTitle="当前账号没有访问此页面所需的权限。菜单隐藏仅用于界面展示，服务端仍会拒绝未授权的请求。"
      extra={
        <Space>
          <Button type="primary" onClick={() => navigate('/dashboard')}>
            返回工作台
          </Button>
          <Button onClick={() => navigate(-1)}>返回上一页</Button>
        </Space>
      }
    />
  )
}

export function NotFoundPage({ standalone = false }: { standalone?: boolean }) {
  const navigate = useNavigate()
  return (
    <div className={standalone ? 'centered-page' : undefined}>
      <Result
        status="404"
        title="404 · 页面不存在"
        subTitle="您访问的地址不存在，或资源已被移动。"
        extra={
          <Space>
            <Button type="primary" onClick={() => navigate('/dashboard')}>
              返回工作台
            </Button>
            <Button onClick={() => navigate(-1)}>返回上一页</Button>
          </Space>
        }
      />
    </div>
  )
}
