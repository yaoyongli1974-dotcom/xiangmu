import { describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import { ProjectsPage } from '../pages/ProjectsPage'
import { listProjects } from '../api/projects'
import { renderWithProviders } from './utils'

vi.mock('../api/projects', () => ({
  listProjects: vi.fn(),
  createProject: vi.fn(),
}))

describe('ProjectsPage', () => {
  it('renders the empty state when the API returns no projects', async () => {
    vi.mocked(listProjects).mockResolvedValue({
      items: [],
      page: 1,
      page_size: 20,
      total: 0,
    })

    renderWithProviders(<ProjectsPage />)

    expect(await screen.findByText('暂无项目')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /创建第一个项目/ })).toBeInTheDocument()
    expect(listProjects).toHaveBeenCalledWith(
      expect.objectContaining({ page: 1, page_size: 20, q: undefined }),
    )
  })
})
