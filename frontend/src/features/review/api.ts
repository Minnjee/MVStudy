import { ApiError, getToken, request, signOut } from '../platform'

type Finding = {
  id: string
  category: 'potential_correctness' | 'style'
  file: string
  severity: string
  line_start: number
  line_end?: number
  title: string
  description: string
  suggestion: string
}
export type ReviewLanguage = 'python' | 'c' | 'java'
export type Review = {
  review_id: string
  submission_id: string | null
  file_id?: string | null
  rule_version: string
  summary: string
  findings: Finding[]
}

async function send(path: string, init: RequestInit, authenticated: boolean): Promise<Review> {
  const headers = new Headers(init.headers)
  const origin = authenticated ? '' : (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')
  if (authenticated) {
    const token = getToken()
    if (token) headers.set('Authorization', 'Bearer ' + token)
  }
  let response: Response
  try {
    response = await fetch(origin + path, { ...init, headers })
  } catch {
    throw new Error('无法连接评审服务，请确认后端已启动。')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    if (authenticated && response.status === 401) {
      signOut()
      throw new Error('登录已失效，请重新登录后再试。')
    }
    throw new Error(data?.error?.message || '评审请求失败，请稍后重试。')
  }
  if (!data || !Array.isArray(data.findings)) throw new Error('没有收到有效的评审结果。')
  return data
}

export function reviewSource(
  source: string, authenticated = false, language: ReviewLanguage = 'python',
): Promise<Review> {
  return send('/api/reviews', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ source, language }),
  }, authenticated)
}

export function fetchReview(reviewId: string): Promise<Review> {
  return send('/api/reviews/' + encodeURIComponent(reviewId), { method: 'GET' }, true)
}

export type SubmissionTarget = { submission_id: string; file_id: string }
export type DiffReport = {
  status: 'completed' | 'no_reference'
  summary: string
  added: number | null
  removed: number | null
  truncated: boolean
  diff: string[]
}

export function reviewSubmission(target: SubmissionTarget): Promise<Review> {
  return send('/api/reviews', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(target),
  }, true)
}

export async function loadComparisonTarget(target: SubmissionTarget, signal: AbortSignal) {
  const submission = await request<{
    assignment_id: string; student_id: string; revision: number
    files: { file_id: string; name: string; kind: string }[]
  }>('/submissions/' + encodeURIComponent(target.submission_id), { signal })
  const file = submission.files.find(item => item.file_id === target.file_id && item.kind === 'code')
  if (!file) throw new Error('此版本没有选中的代码文件，请重新选择。')
  const assignment = await request<{ title: string; reference_file_id?: string | null }>(
    '/assignments/' + encodeURIComponent(submission.assignment_id), { signal },
  )
  return {
    name: file.name, studentId: submission.student_id, revision: submission.revision, title: assignment.title,
    referenceId: assignment.reference_file_id,
  }
}

export function compareSubmission(target: SubmissionTarget, referenceId: string | null | undefined, signal: AbortSignal) {
  return request<DiffReport>('/reviews/diff', {
    method: 'POST', signal,
    body: JSON.stringify({ ...target, reference_file_id: referenceId ?? undefined }),
  })
}

export type ReviewAssignment = { assignment_id: string; class_id: string; title: string }
export type ReviewStudent = { student_id: string; submission_id: string | null; revision: number | null }
export type ReviewVersion = {
  submission_id: string
  revision: number
  files: { file_id: string; name: string; kind: string; encoding: string | null; byte_size: number }[]
}

export async function reviewAssignments(signal: AbortSignal) {
  return (await request<{ items: ReviewAssignment[] }>('/assignments', { signal })).items
}

export async function reviewRoster(assignment: string, signal: AbortSignal) {
  const path = '/assignments/' + encodeURIComponent(assignment) + '/gradebook'
  const { items } = await request<{ items: ReviewStudent[] }>(path, { signal })
  // Keep only identifiers needed to pick a submission, without scores or comments.
  return items.map(({ student_id, submission_id, revision }) => ({ student_id, submission_id, revision }))
}

export async function reviewVersions(assignment: string, student: string, signal: AbortSignal) {
  const path = '/assignments/' + encodeURIComponent(assignment) + '/submissions?student_id=' + encodeURIComponent(student)
  const { items } = await request<{ items: ReviewVersion[] }>(path, { signal })
  return items.map(({ submission_id, revision, files }) => ({
    submission_id, revision,
    files: files.filter(file => file.kind === 'code' && file.encoding === 'utf-8' && file.byte_size > 0),
  }))
}

// 平台请求遇到 401 会清除令牌，页面还需同时移除身份与已展示的内容。
export function assistantFailure(error: unknown, fallback: string) {
  if (error instanceof ApiError && error.status === 401) {
    signOut()
    return '登录已失效，请重新登录。'
  }
  return error instanceof Error ? error.message : fallback
}

type Course = { case_id: string; version: number }
type Answer = {
  status: 'answered' | 'insufficient_evidence'
  answer: string
  citations: { material_id: string; locator: string }[]
}

export function askCourse({ case_id, version }: Course, question: string) {
  return request<Answer>('/questions', {
    method: 'POST', body: JSON.stringify({ case_id, version, question }),
  })
}

type RunResult = {
  run_id: string
  status: 'queued' | 'running' | 'succeeded' | 'failed'
  outputs?: { file_id: string; label: string }[]
  error?: { message: string } | null
}

type RunAction = (Course & {
  intent: 'run'; algorithm_id: string; algorithm_version: string; input_file_id: string
}) | { intent: 'run_status'; run_id: string }

export async function runTurn(action: RunAction) {
  // G1 显式操作只携带登记算法、图片或运行编号，不经过模型分类。
  const body = action.intent === 'run'
    ? { ...action, message: '运行教学算法', params: {} }
    : { ...action, message: '查询运行进度' }
  const turn = await request<{ state: string; message?: string; result?: RunResult }>('/assistant/turns', {
    method: 'POST', body: JSON.stringify(body),
  })
  if (turn.state === 'needs_input') throw new Error(turn.message || '请补全实验信息。')
  if (!turn.result?.run_id || (action.intent === 'run_status' && turn.result.run_id !== action.run_id)) {
    throw new Error('没有收到匹配的运行编号，请先核实运行记录。')
  }
  return turn.result
}

type ClassSummary = {
  class_id: string; as_of: string; submitted_pairs: number; assigned_pairs: number
  completion_rate: number | null; run_success_rate: number | null
  top_topics: { topic: string; count: number }[]
}

export function classSummary(id: string, from: Date, to: Date, signal: AbortSignal) {
  const range = new URLSearchParams({ from: from.toISOString(), to: to.toISOString() })
  return request<ClassSummary>('/classes/' + encodeURIComponent(id) + '/analytics?' + range, { signal })
}

export async function checkHealth() {
  return (await request<{ status: string }>('/health', { cache: 'no-store' }))?.status === 'ok'
}
