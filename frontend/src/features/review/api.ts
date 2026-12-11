import { getToken, signOut } from '../platform'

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
export type Review = { review_id: string; rule_version: string; summary: string; findings: Finding[] }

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
