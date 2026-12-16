import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { DocumentCenterPage } from '../pages/DocumentCenterPage'
import { ApiError } from '../api/client'
import { deleteDocument, downloadDocument, listDocuments, uploadDocument } from '../api/documents'
import type * as DocumentsApi from '../api/documents'
import type { FileObjectOut } from '../api/documents'
import { listProjects } from '../api/projects'
import type { Project } from '../api/types'
import { renderWithProviders } from './utils'

vi.mock('../api/documents', async (importOriginal) => {
  const actual = await importOriginal<typeof DocumentsApi>()
  return {
    ...actual,
    listDocuments: vi.fn(),
    uploadDocument: vi.fn(),
    downloadDocument: vi.fn(),
    deleteDocument: vi.fn(),
  }
})

vi.mock('../api/projects', () => ({
  listProjects: vi.fn(),
  createProject: vi.fn(),
}))

const PROJECT_A: Project = {
  id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  code: 'PA',
  name: '项目甲',
  status: 'active',
  created_at: '2026-12-16T00:00:00Z',
  updated_at: '2026-12-16T00:00:00Z',
  start_date: null,
  end_date: null,
}
const PROJECT_B: Project = {
  id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
  code: 'PB',
  name: '项目乙',
  status: 'active',
  created_at: '2026-12-16T00:00:00Z',
  updated_at: '2026-12-16T00:00:00Z',
  start_date: null,
  end_date: null,
}

const FILE_A: FileObjectOut = {
  id: '11111111-1111-4111-8111-111111111111',
  project_id: PROJECT_A.id,
  uploaded_by: 'u1',
  original_name: 'test-plan.pdf',
  content_type: 'application/pdf',
  size_bytes: 2048,
  sha256: 'a'.repeat(64),
  storage_backend: 'local',
  status: 'active',
  reference_count: 1,
  created_at: '2026-12-16T00:00:00Z',
}
const PUBLIC_FILE: FileObjectOut = {
  ...FILE_A,
  id: '22222222-2222-4222-8222-222222222222',
  project_id: null,
  original_name: 'public.txt',
  content_type: 'text/plain',
  reference_count: 0,
}

function pageOf(items: FileObjectOut[], nextCursor: string | null = null) {
  return { items, page: 1, page_size: 20, total: items.length, next_cursor: nextCursor }
}

function serverFilter(params: {
  projectId?: string
  scope?: 'all' | 'public'
  keyword?: string
}) {
  const term = (params.keyword ?? '').toLowerCase()
  let items = [FILE_A, PUBLIC_FILE]
  if (params.projectId) items = items.filter((item) => item.project_id === params.projectId)
  else if (params.scope === 'public') items = items.filter((item) => item.project_id === null)
  if (term) items = items.filter((item) => item.original_name.toLowerCase().includes(term))
  return pageOf(items)
}

describe('DocumentCenterPage', () => {
  beforeEach(() => {
    vi.mocked(listProjects).mockResolvedValue({
      items: [PROJECT_A, PROJECT_B],
      page: 1,
      page_size: 100,
      total: 2,
    })
    vi.mocked(listDocuments).mockImplementation(async (params) => serverFilter(params ?? {}))
  })

  it('lists files with status/reference and filters public vs project scopes', async () => {
    renderWithProviders(<DocumentCenterPage />)
    expect(await screen.findByText('test-plan.pdf')).toBeInTheDocument()
    expect(screen.getByText('public.txt')).toBeInTheDocument()
    expect(screen.getByText('1 个业务对象')).toBeInTheDocument()

    // Switch to public-only view → only public file remains.
    const scopeSelect = screen.getAllByRole('combobox')[0]
    fireEvent.mouseDown(scopeSelect!)
    fireEvent.click(await screen.findByTitle('租户公共资料'))
    await waitFor(() => {
      expect(screen.queryByText('test-plan.pdf')).not.toBeInTheDocument()
    })
    expect(await screen.findByText('public.txt')).toBeInTheDocument()
  })

  it('reloads when switching project and never keeps previous project files', async () => {
    vi.mocked(listDocuments).mockResolvedValueOnce(pageOf([FILE_A, PUBLIC_FILE]))
    renderWithProviders(<DocumentCenterPage />)
    await screen.findByText('test-plan.pdf')

    const scopeSelect = screen.getAllByRole('combobox')[0]
    fireEvent.mouseDown(scopeSelect!)
    fireEvent.click(await screen.findByTitle('项目资料'))

    // Selecting a project triggers a scoped query for only that project.
    vi.mocked(listDocuments).mockResolvedValue(
      pageOf([{ ...FILE_A, id: '33333333-3333-4333-8333-333333333333', project_id: PROJECT_B.id, original_name: 'b-only.pdf' }]),
    )
    const selects = screen.getAllByRole('combobox')
    fireEvent.mouseDown(selects[1]!)
    fireEvent.click(await screen.findByTitle('项目乙 (PB)'))

    expect(await screen.findByText('b-only.pdf')).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.queryByText('test-plan.pdf')).not.toBeInTheDocument()
    })
    expect(listDocuments).toHaveBeenLastCalledWith(
      expect.objectContaining({ projectId: PROJECT_B.id }),
    )
  })

  it('shows a reference-protection warning when deleting a referenced file is rejected', async () => {
    vi.mocked(deleteDocument).mockRejectedValue(
      new ApiError({
        status: 409,
        code: 'file_in_use',
        message: 'File is still referenced by evidence attachments',
        details: { reference_count: 1 },
      }),
    )
    renderWithProviders(<DocumentCenterPage />)
    await screen.findByText('test-plan.pdf')

    const deleteButtons = screen.getAllByRole('button', { name: /删除/ })
    fireEvent.click(deleteButtons[0]!)
    const confirm = await screen.findByRole('button', { name: /^删 除$|^删除$/ })
    fireEvent.click(confirm)

    await waitFor(() => {
      expect(screen.getByText(/仍被 1 条工程证据引用/)).toBeInTheDocument()
    })
  })

  it('shows a permission error when download is forbidden or not found', async () => {
    vi.mocked(downloadDocument).mockRejectedValue(
      new ApiError({ status: 404, code: 'not_found', message: 'File not found' }),
    )
    renderWithProviders(<DocumentCenterPage />)
    await screen.findByText('test-plan.pdf')
    const downloadButtons = screen.getAllByRole('button', { name: /下载/ })
    fireEvent.click(downloadButtons[0]!)
    await waitFor(() => {
      expect(screen.getByText(/文件不存在，或您无权访问该项目资料/)).toBeInTheDocument()
    })
  })

  it('sends keyword search to the backend and resets cursor pagination', async () => {
    renderWithProviders(<DocumentCenterPage />)
    await screen.findByText('test-plan.pdf')
    const search = screen.getByPlaceholderText('按文件名搜索（服务端全量查询）')
    fireEvent.change(search, { target: { value: 'public' } })
    await waitFor(() => {
      expect(listDocuments).toHaveBeenLastCalledWith(
        expect.objectContaining({ keyword: 'public', cursor: undefined }),
      )
    })
    expect(await screen.findByText('public.txt')).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.queryByText('test-plan.pdf')).not.toBeInTheDocument()
    })
  })

  it('paginates with server next_cursor and supports going back', async () => {
    vi.mocked(listDocuments)
      .mockResolvedValueOnce(pageOf([FILE_A], 'cursor-1'))
      .mockResolvedValueOnce(
        pageOf([{ ...PUBLIC_FILE, id: '33333333-3333-4333-8333-333333333333', original_name: 'page-two.txt' }], null),
      )
    renderWithProviders(<DocumentCenterPage />)
    await screen.findByText('test-plan.pdf')

    fireEvent.click(screen.getByRole('button', { name: '下一页' }))
    expect(await screen.findByText('page-two.txt')).toBeInTheDocument()
    expect(listDocuments).toHaveBeenLastCalledWith(
      expect.objectContaining({ cursor: 'cursor-1' }),
    )

    fireEvent.click(screen.getByRole('button', { name: '上一页' }))
    expect(await screen.findByText('test-plan.pdf')).toBeInTheDocument()
    expect(listDocuments).toHaveBeenLastCalledWith(
      expect.objectContaining({ cursor: undefined }),
    )
  })

  it('shows a project prompt and does not query project files until a project is chosen', async () => {
    renderWithProviders(<DocumentCenterPage />)
    await screen.findByText('test-plan.pdf')
    vi.mocked(listDocuments).mockClear()

    const scopeSelect = screen.getAllByRole('combobox')[0]
    fireEvent.mouseDown(scopeSelect!)
    fireEvent.click(await screen.findByTitle('项目资料'))

    expect(
      await screen.findByText('请选择项目后查看项目资料'),
    ).toBeInTheDocument()
    expect(listDocuments).not.toHaveBeenCalled()
    expect(screen.queryByText('test-plan.pdf')).not.toBeInTheDocument()
  })

  it('uploads a selected file into the chosen scope', async () => {
    vi.mocked(uploadDocument).mockResolvedValue(FILE_A)
    renderWithProviders(<DocumentCenterPage />)
    await screen.findByText('test-plan.pdf')

    const input = document.querySelector('input[type="file"]') as HTMLInputElement | null
    if (!input) throw new Error('file input missing')
    const file = new File(['hello'], 'new.txt', { type: 'text/plain' })
    fireEvent.change(input, { target: { files: [file] } })
    await waitFor(() => {
      expect(screen.getByText('new.txt')).toBeInTheDocument()
    })
    const uploadButton = screen.getByRole('button', { name: /上\s*传/ })
    fireEvent.click(uploadButton)
    await waitFor(() => {
      expect(uploadDocument).toHaveBeenCalled()
    })
  })
})
