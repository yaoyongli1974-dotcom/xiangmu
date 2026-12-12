import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Button, Result, Typography } from 'antd'

interface Props {
  children: ReactNode
}

interface State {
  error: Error | null
}

/** Last-resort error boundary so a render crash never produces a blank page. */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Keep the details in the console for local diagnosis; never render a
    // stack trace to end users.
    console.error('Unhandled UI error', error, info.componentStack)
  }

  render() {
    if (this.state.error) {
      return (
        <Result
          status="500"
          title="页面出现异常"
          subTitle="应用遇到了未预期的问题。您可以重新加载页面；若问题持续，请联系管理员。"
          extra={
            <Button type="primary" onClick={() => window.location.reload()}>
              重新加载页面
            </Button>
          }
        >
          <Typography.Paragraph type="secondary" style={{ textAlign: 'center' }}>
            {this.state.error.message}
          </Typography.Paragraph>
        </Result>
      )
    }
    return this.props.children
  }
}
