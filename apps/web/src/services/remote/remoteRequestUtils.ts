import { PortalApiError } from '../contracts/financeUtils.ts'

export const DEFAULT_REQUEST_TIMEOUT_MS = 15_000

/**
 * Deduplicates concurrent identical in-flight async requests (e.g., GET calls shared across
 * dashboard shell, StrictMode double-mounts, and active child modules).
 */
export class InFlightRequestDeduplicator {
  private readonly pending = new Map<string, Promise<unknown>>()

  run<T>(key: string, factory: () => Promise<T>): Promise<T> {
    const existing = this.pending.get(key)
    if (existing) {
      return existing as Promise<T>
    }

    let rawPromise: Promise<T>
    try {
      rawPromise = factory()
    } catch (err) {
      rawPromise = Promise.reject(err)
    }

    const promise = rawPromise.finally(() => {
      if (this.pending.get(key) === promise) {
        this.pending.delete(key)
      }
    })

    this.pending.set(key, promise)
    return promise
  }

  get size(): number {
    return this.pending.size
  }
}

export function isAbortException(error: unknown): boolean {
  if (!error || typeof error !== 'object') return false
  const name = 'name' in error ? String((error as { name?: unknown }).name) : ''
  return name === 'AbortError'
}

export function classifyFetchAbortError(
  error: unknown,
  context: {
    timedOut: boolean
    externalAborted: boolean
    timeoutMs?: number
  },
): unknown {
  if (context.externalAborted) {
    return error
  }

  if (context.timedOut || isAbortException(error)) {
    const seconds = Math.max(1, Math.round((context.timeoutMs ?? DEFAULT_REQUEST_TIMEOUT_MS) / 1000))
    return new PortalApiError(
      `Permintaan ke server melebihi batas waktu (${seconds} detik). Silakan periksa koneksi atau muat ulang halaman.`,
      408,
      'REQUEST_TIMEOUT',
    )
  }

  return error
}
