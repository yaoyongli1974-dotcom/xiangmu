import { describe, expect, it } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { AuthContext } from '../auth/AuthContext'
import { routes } from '../router'
import { makeAuthValue } from './utils'

describe('route guards', () => {
  it('redirects an anonymous user from a protected route to /login', async () => {
    const router = createMemoryRouter(routes, { initialEntries: ['/projects'] })
    const auth = makeAuthValue({
      status: 'anonymous',
      user: null,
      tenant: null,
      membership: null,
      memberships: [],
      permissions: [],
      roles: [],
    })

    render(
      <AuthContext.Provider value={auth}>
        <RouterProvider router={router} />
      </AuthContext.Provider>,
    )

    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
    expect(await screen.findByText('登录筑序')).toBeInTheDocument()
  })
})
