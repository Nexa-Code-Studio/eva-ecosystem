import assert from 'node:assert/strict'
import test from 'node:test'
import {
  buildLoginRedirectTarget,
  decodeJwtPayload,
  getJwtExpirationMs,
  hasValidAdminSession,
  isJwtTokenExpired,
  sanitizeAdminNextPath,
} from '../../src/services/portal/sessionAuth.ts'

function createJwt(payload: Record<string, unknown>): string {
  const encodeSegment = (obj: Record<string, unknown>) =>
    Buffer.from(JSON.stringify(obj), 'utf8').toString('base64url')
  return `${encodeSegment({ alg: 'HS256', typ: 'JWT' })}.${encodeSegment(payload)}.sig`
}

test('decodeJwtPayload and getJwtExpirationMs parse valid JWT claims cleanly', () => {
  const expSec = 1_800_000_000
  const token = createJwt({ sub: 'admin-1', exp: expSec, type: 'access' })
  const payload = decodeJwtPayload(token)
  assert.equal(payload?.sub, 'admin-1')
  assert.equal(getJwtExpirationMs(token), expSec * 1000)

  assert.equal(decodeJwtPayload('not-a-jwt'), null)
  assert.equal(getJwtExpirationMs(createJwt({ sub: 'no-exp' })), null)
})

test('isJwtTokenExpired rejects expired, near-expiry, malformed, and missing tokens', () => {
  const nowMs = 1_750_000_000_000
  const validFutureToken = createJwt({ exp: Math.floor((nowMs + 120_000) / 1000) })
  const withinSkewToken = createJwt({ exp: Math.floor((nowMs + 2_000) / 1000) })
  const expiredToken = createJwt({ exp: Math.floor((nowMs - 10_000) / 1000) })

  assert.equal(isJwtTokenExpired(validFutureToken, nowMs), false)
  assert.equal(isJwtTokenExpired(withinSkewToken, nowMs), true)
  assert.equal(isJwtTokenExpired(expiredToken, nowMs), true)
  assert.equal(isJwtTokenExpired('bad.token', nowMs), true)
  assert.equal(isJwtTokenExpired('', nowMs), true)
  assert.equal(isJwtTokenExpired(undefined, nowMs), true)
})

test('hasValidAdminSession validates role, accessToken, and expiration together', () => {
  const nowMs = 1_750_000_000_000
  const freshToken = createJwt({ exp: Math.floor((nowMs + 600_000) / 1000) })
  const expiredToken = createJwt({ exp: Math.floor((nowMs - 60_000) / 1000) })

  assert.equal(
    hasValidAdminSession(
      { role: 'admin', email: 'admin@eva.id', accessToken: freshToken, loginAt: '2026-12-05T10:00:00Z' },
      nowMs,
    ),
    true,
  )
  assert.equal(
    hasValidAdminSession(
      { role: 'admin', email: 'admin@eva.id', accessToken: expiredToken, loginAt: '2026-12-04T10:00:00Z' },
      nowMs,
    ),
    false,
  )
  assert.equal(
    hasValidAdminSession(
      { role: 'admin', email: 'admin@eva.id', loginAt: '2026-12-05T10:00:00Z' },
      nowMs,
    ),
    false,
  )
  assert.equal(hasValidAdminSession(null, nowMs), false)
})

test('sanitizeAdminNextPath and buildLoginRedirectTarget prevent open redirects and keep safe admin path', () => {
  assert.equal(sanitizeAdminNextPath('/admin/users-coins?tab=coins'), '/admin/users-coins?tab=coins')
  assert.equal(sanitizeAdminNextPath('/admin'), '/admin')
  assert.equal(sanitizeAdminNextPath('https://evil.com/phish'), '/admin/dashboard')
  assert.equal(sanitizeAdminNextPath('//evil.com'), '/admin/dashboard')
  assert.equal(sanitizeAdminNextPath('/admin-fake'), '/admin/dashboard')
  assert.equal(sanitizeAdminNextPath('/feedback'), '/admin/dashboard')

  assert.equal(
    buildLoginRedirectTarget('/admin/finance', '?tab=money_in', 'session_expired'),
    '/login?reason=session_expired&next=%2Fadmin%2Ffinance%3Ftab%3Dmoney_in',
  )
  assert.equal(
    buildLoginRedirectTarget('/admin/monitoring', ''),
    '/login?next=%2Fadmin%2Fmonitoring',
  )
})
