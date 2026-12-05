import type { PortalSession } from '../../types/domain/portal.ts'

export const DEFAULT_JWT_CLOCK_SKEW_MS = 5000
export const DEFAULT_ADMIN_HOME_PATH = '/admin/dashboard'
const SESSION_EXPIRED_NOTICE_KEY = 'eva_admin_session_expired_notice'

export function markSessionExpiredNotice(): void {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.setItem(SESSION_EXPIRED_NOTICE_KEY, '1')
  } catch {
    // Ignore storage access errors
  }
}

export function hasSessionExpiredNotice(): boolean {
  if (typeof window === 'undefined') return false
  try {
    return window.sessionStorage.getItem(SESSION_EXPIRED_NOTICE_KEY) === '1'
  } catch {
    return false
  }
}

export function clearSessionExpiredNotice(): void {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.removeItem(SESSION_EXPIRED_NOTICE_KEY)
  } catch {
    // Ignore storage access errors
  }
}

function decodeBase64Url(segment: string): string | null {
  if (!segment) return null
  const normalized = segment.replace(/-/g, '+').replace(/_/g, '/')
  const paddingLength = (4 - (normalized.length % 4)) % 4
  const padded = normalized + '='.repeat(paddingLength)

  try {
    const binary = globalThis.atob(padded)
    const bytes = Uint8Array.from(binary, (ch) => ch.charCodeAt(0))
    return new TextDecoder().decode(bytes)
  } catch {
    return null
  }
}

export function decodeJwtPayload(token: string): Record<string, unknown> | null {
  const parts = token.trim().split('.')
  if (parts.length !== 3 || !parts[1]) return null

  const jsonText = decodeBase64Url(parts[1])
  if (!jsonText) return null

  try {
    const parsed: unknown = JSON.parse(jsonText)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return null
    }
    return parsed as Record<string, unknown>
  } catch {
    return null
  }
}

export function getJwtExpirationMs(token: string | null | undefined): number | null {
  if (!token || typeof token !== 'string') return null
  const payload = decodeJwtPayload(token)
  if (!payload) return null
  const exp = payload.exp
  if (typeof exp !== 'number' || !Number.isFinite(exp) || exp <= 0) {
    return null
  }
  return exp * 1000
}

export function isJwtTokenExpired(
  token: string | null | undefined,
  nowMs: number = Date.now(),
  clockSkewMs: number = DEFAULT_JWT_CLOCK_SKEW_MS,
): boolean {
  const expMs = getJwtExpirationMs(token)
  if (expMs === null) return true
  return nowMs >= expMs - clockSkewMs
}

export function hasValidAdminSession(
  session: PortalSession | null | undefined,
  nowMs: number = Date.now(),
): boolean {
  if (!session || session.role !== 'admin') return false
  return !isJwtTokenExpired(session.accessToken, nowMs)
}

export function sanitizeAdminNextPath(candidate: string | null | undefined): string {
  const trimmed = (candidate ?? '').trim()
  if (!trimmed.startsWith('/')) return DEFAULT_ADMIN_HOME_PATH
  if (trimmed.startsWith('//') || trimmed.startsWith('/\\')) return DEFAULT_ADMIN_HOME_PATH

  if (
    trimmed === '/admin' ||
    trimmed.startsWith('/admin/') ||
    trimmed.startsWith('/admin?')
  ) {
    return trimmed
  }
  return DEFAULT_ADMIN_HOME_PATH
}

export function buildLoginRedirectTarget(
  pathname: string,
  search = '',
  reason?: 'session_expired',
): string {
  const params = new URLSearchParams()
  if (reason) {
    params.set('reason', reason)
  }
  const safeNext = sanitizeAdminNextPath(`${pathname}${search}`)
  if (safeNext) {
    params.set('next', safeNext)
  }
  const qs = params.toString()
  return qs ? `/login?${qs}` : '/login'
}
