import type { ReactNode } from 'react'
import { Alert, Button, Empty, Spin } from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import { errorMessage } from '../api/client'

export function FullPageSpin({ tip = '正在加载…' }: { tip?: string }) {
  return (
    <div className="centered-page" role="status" aria-live="polite">
      <Spin size="large" tip={tip} />
    </div>
  )
}

export function LoadingBlock({ tip = '正在加载…' }: { tip?: string }) {
  return (
    <div className="loading-block" role="status" aria-live="polite">
      <Spin tip={tip}>
        <div className="loading-block__placeholder" />
      </Spin>
    </div>
  )
}

export function ErrorState({
  error,
  onRetry,
  title = '加载失败',
}: {
  error: unknown
  onRetry?: () => void
  title?: string
}) {
  return (
    <Alert
      type="error"
      showIcon
      message={title}
      description={errorMessage(error)}
      action={
        onRetry ? (
          <Button size="small" icon={<ReloadOutlined />} onClick={onRetry}>
            重试
          </Button>
        ) : undefined
      }
    />
  )
}

export function EmptyState({
  description,
  children,
}: {
  description: string
  children?: ReactNode
}) {
  return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={description}>{children}</Empty>
}
