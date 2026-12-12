import { describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ApiError } from '../api/client'
import { LoginPage } from '../pages/LoginPage'
import { makeAuthValue, renderWithProviders } from './utils'

describe('LoginPage', () => {
  it('validates required email and password before calling the API', async () => {
    const user = userEvent.setup()
    const login = vi.fn()
    renderWithProviders(
      <LoginPage />,
      makeAuthValue({ status: 'anonymous', user: null, tenant: null, login }),
    )

    await user.click(screen.getByRole('button', { name: '登录' }))

    expect(await screen.findByText('请输入邮箱')).toBeInTheDocument()
    expect(await screen.findByText('请输入密码')).toBeInTheDocument()
    expect(login).not.toHaveBeenCalled()
  })

  it('rejects malformed email addresses before submit', async () => {
    const user = userEvent.setup()
    const login = vi.fn()
    renderWithProviders(
      <LoginPage />,
      makeAuthValue({ status: 'anonymous', user: null, tenant: null, login }),
    )

    await user.type(screen.getByPlaceholderText('name@company.com'), 'not-an-email')
    await user.type(screen.getByPlaceholderText('请输入密码'), 'secret123')
    await user.click(screen.getByRole('button', { name: '登录' }))

    expect(await screen.findByText('请输入有效的邮箱地址')).toBeInTheDocument()
    expect(login).not.toHaveBeenCalled()
  })

  it('shows a lockout message for a 429 API error', async () => {
    const user = userEvent.setup()
    const login = vi.fn(async () => {
      throw new ApiError({
        status: 429,
        code: 'rate_limited',
        message: '登录尝试过多，请 15 分钟后再试',
        requestId: 'req-lock-1',
      })
    })
    renderWithProviders(
      <LoginPage />,
      makeAuthValue({ status: 'anonymous', user: null, tenant: null, login }),
    )

    await user.type(screen.getByPlaceholderText('name@company.com'), 'admin@example.com')
    await user.type(screen.getByPlaceholderText('请输入密码'), 'secret123')
    await user.click(screen.getByRole('button', { name: '登录' }))

    expect(await screen.findByText('登录尝试受限')).toBeInTheDocument()
    expect(screen.getByText(/账号或来源地址已被临时锁定/)).toBeInTheDocument()
    expect(screen.getAllByText(/req-lock-1/).length).toBeGreaterThan(0)
  })
})
