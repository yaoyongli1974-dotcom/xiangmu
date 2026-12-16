import { get, patch, post } from './client'
import { normalizePage } from './normalize'
import type {
  Contract,
  ContractChange,
  ContractChangeCreateInput,
  ContractCreateInput,
  ContractPaymentSummary,
  ContractReviewInput,
  ContractUpdateInput,
  ContractVersion,
  Page,
  PaymentPlan,
  PaymentPlanCreateInput,
  PaymentPlanUpdateInput,
  PaymentReceipt,
  PaymentReceiptCreateInput,
  UUID,
} from './types'

export interface ContractListParams {
  page?: number
  page_size?: number
  project_id?: UUID
  status?: string
  keyword?: string
}

export interface ContractChangeListParams {
  page?: number
  page_size?: number
  status?: string
}

function asArray<T>(raw: unknown): T[] {
  return Array.isArray(raw) ? (raw as T[]) : []
}

export async function listContracts(params: ContractListParams = {}): Promise<Page<Contract>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>('/contracts', {
    page,
    page_size: pageSize,
    project_id: params.project_id,
    status: params.status,
    keyword: params.keyword || undefined,
  })
  return normalizePage(raw as Page<Contract>, (item) => item as Contract, {
    page,
    page_size: pageSize,
  })
}

export async function getContract(contractId: UUID): Promise<Contract> {
  return get<Contract>(`/contracts/${contractId}`)
}

export async function updateContract(
  contractId: UUID,
  input: ContractUpdateInput,
): Promise<Contract> {
  return patch<Contract>(`/contracts/${contractId}`, input)
}

export async function submitContract(contractId: UUID): Promise<Contract> {
  return post<Contract>(`/contracts/${contractId}/submit`, {})
}

export async function reviewContract(
  contractId: UUID,
  input: ContractReviewInput,
): Promise<Contract> {
  return post<Contract>(`/contracts/${contractId}/review`, input)
}

export async function listContractVersions(contractId: UUID): Promise<ContractVersion[]> {
  return asArray<ContractVersion>(await get<unknown>(`/contracts/${contractId}/versions`))
}

export async function listProjectContracts(
  projectId: UUID,
  params: { page?: number; page_size?: number; status?: string } = {},
): Promise<Page<Contract>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>(`/projects/${projectId}/contracts`, {
    page,
    page_size: pageSize,
    status: params.status,
  })
  return normalizePage(raw as Page<Contract>, (item) => item as Contract, {
    page,
    page_size: pageSize,
  })
}

export async function createContract(
  projectId: UUID,
  input: ContractCreateInput,
): Promise<Contract> {
  return post<Contract>(`/projects/${projectId}/contracts`, input)
}

export async function listContractChanges(contractId: UUID): Promise<ContractChange[]> {
  return asArray<ContractChange>(await get<unknown>(`/contracts/${contractId}/changes`))
}

export async function listGlobalChanges(
  params: ContractChangeListParams = {},
): Promise<Page<ContractChange>> {
  const page = params.page ?? 1
  const pageSize = params.page_size ?? 20
  const raw = await get<unknown>('/contract-changes', {
    page,
    page_size: pageSize,
    status: params.status,
  })
  return normalizePage(raw as Page<ContractChange>, (item) => item as ContractChange, {
    page,
    page_size: pageSize,
  })
}

export async function createContractChange(
  contractId: UUID,
  input: ContractChangeCreateInput,
): Promise<ContractChange> {
  return post<ContractChange>(`/contracts/${contractId}/changes`, input)
}

export async function updateContractChange(
  changeId: UUID,
  input: ContractChangeCreateInput,
): Promise<ContractChange> {
  return patch<ContractChange>(`/contract-changes/${changeId}`, input)
}

export async function submitContractChange(changeId: UUID): Promise<ContractChange> {
  return post<ContractChange>(`/contract-changes/${changeId}/submit`, {})
}

export async function reviewContractChange(
  changeId: UUID,
  input: ContractReviewInput,
): Promise<ContractChange> {
  return post<ContractChange>(`/contract-changes/${changeId}/review`, input)
}

export async function listPaymentPlans(contractId: UUID): Promise<PaymentPlan[]> {
  return asArray<PaymentPlan>(await get<unknown>(`/contracts/${contractId}/payment-plans`))
}

export async function createPaymentPlan(
  contractId: UUID,
  input: PaymentPlanCreateInput,
): Promise<PaymentPlan> {
  return post<PaymentPlan>(`/contracts/${contractId}/payment-plans`, input)
}

export async function updatePaymentPlan(
  planId: UUID,
  input: PaymentPlanUpdateInput,
): Promise<PaymentPlan> {
  return patch<PaymentPlan>(`/payment-plans/${planId}`, input)
}

export async function cancelPaymentPlan(planId: UUID): Promise<PaymentPlan> {
  return updatePaymentPlan(planId, { cancelled: true })
}

export async function listReceipts(contractId: UUID): Promise<PaymentReceipt[]> {
  return asArray<PaymentReceipt>(await get<unknown>(`/contracts/${contractId}/receipts`))
}

export async function registerReceipt(
  contractId: UUID,
  input: PaymentReceiptCreateInput,
  idempotencyKey?: string,
): Promise<PaymentReceipt> {
  return post<PaymentReceipt>(`/contracts/${contractId}/receipts`, input, {
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined,
  })
}

export async function reverseReceipt(receiptId: UUID, reason: string): Promise<PaymentReceipt> {
  return post<PaymentReceipt>(`/payment-receipts/${receiptId}/reverse`, { reason })
}

export async function getPaymentSummary(contractId: UUID): Promise<ContractPaymentSummary> {
  return get<ContractPaymentSummary>(`/contracts/${contractId}/payment-summary`)
}
