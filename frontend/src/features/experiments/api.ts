import { getToken } from '../platform'

export type ParamRule = {
  type: 'integer' | 'number' | 'string'
  minimum?: number
  maximum?: number
  default?: number | string
}
export type Algorithm = {
  algorithm_id: string
  algorithm_version: string
  name: string
  input_schema: {
    properties: { params: { properties: Record<string, ParamRule> } }
  }
  timeout_s: number
}
export type Run = {
  run_id: string
  status: 'queued' | 'running' | 'succeeded' | 'failed'
  outputs: { file_id: string; label: string }[]
  elapsed_ms: number | null
  error: { code: string; message: string } | null
}

const BASE = import.meta.env.VITE_API_URL || ''

/**
 * 14 号票起本域已注册进正式应用，身份与其它域一致走 01 号的 Bearer 凭证。
 * 不再发 X-Actor：后端只在本地测试宿主才认那个请求头，正式应用里它等于未登录。
 */
function authHeaders(): Headers {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  return headers
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = authHeaders()
  new Headers(init.headers).forEach((value, key) => headers.set(key, value))
  const response = await fetch(`${BASE}${path}`, { ...init, headers })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(data.error?.message || `请求失败（${response.status}）`)
  return data as T
}

/** A1：取指定案例版本绑定的登记算法；参数由该版本的 case_algorithms 决定。 */
export function listAlgorithms(caseId = 'edge-case', version = 1): Promise<{ items: Algorithm[] }> {
  return request(`/api/algorithms?case_id=${encodeURIComponent(caseId)}&version=${version}`)
}

export function submitRun(body: {
  case_id: string
  version: number
  algorithm_id: string
  algorithm_version: string
  input_file_id: string
  params: Record<string, number | string>
}): Promise<{ run_id: string; status: string }> {
  return request('/api/runs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function getRun(runId: string): Promise<Run> {
  return request(`/api/runs/${runId}`)
}

export function outputUrl(runId: string, fileId: string): string {
  return `${BASE}/api/runs/${encodeURIComponent(runId)}/outputs/${encodeURIComponent(fileId)}`
}

/** 产物按运行编号取，并带上本人的 Bearer 凭证。 */
export async function fetchOutput(runId: string, fileId: string): Promise<Blob> {
  const response = await fetch(outputUrl(runId, fileId), {
    headers: authHeaders(),
  })
  if (!response.ok) throw new Error(`产物下载失败（${response.status}）`)
  return response.blob()
}

/** 本地样例：把选中的图片登记为 file_id。F1 就绪后改走 F1 上传。 */
export async function registerLocalImage(file: File): Promise<{ file_id: string }> {
  const form = new FormData()
  form.append('file', file)
  const response = await fetch(`${BASE}/api/experiments/local-files`, {
    method: 'POST',
    headers: authHeaders(),
    body: form,
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(data.error?.message || '图片登记失败')
  return data
}
