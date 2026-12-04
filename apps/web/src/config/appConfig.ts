/**
 * Single-Point Application Configuration (`appConfig`)
 *
 * Variabel Environment yang didukung:
 * - VITE_API_BASE_URL: URL base FastAPI backend (default: 'http://localhost:8888/api/v1')
 */
export const APP_CONFIG = {
  apiBaseUrl:
    (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() ||
    'http://localhost:8888/api/v1',
} as const
