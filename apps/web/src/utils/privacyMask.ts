/**
 * UI display masking helpers for protecting general user PII (name & email)
 * while preserving underlying client-side searchability.
 */

export function maskDisplayName(value: string | null | undefined): string {
  const trimmed = (value ?? '').trim()
  if (!trimmed) return '-'

  return trimmed
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => {
      const firstChar = Array.from(word)[0] ?? ''
      return firstChar ? `${firstChar}****` : '****'
    })
    .join(' ')
}

export function maskEmail(value: string | null | undefined): string {
  const trimmed = (value ?? '').trim()
  if (!trimmed) return '-'

  const atIndex = trimmed.indexOf('@')
  if (atIndex <= 0 || atIndex === trimmed.length - 1) {
    const firstChar = Array.from(trimmed)[0] ?? ''
    return firstChar ? `${firstChar}****` : '****'
  }

  const localPart = trimmed.slice(0, atIndex)
  const domainPart = trimmed.slice(atIndex + 1)
  const firstLocal = Array.from(localPart)[0] ?? ''
  return `${firstLocal}****@${domainPart}`
}
