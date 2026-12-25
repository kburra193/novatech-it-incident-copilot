import { useCallback, useEffect, useState } from 'react'

export class ApiError extends Error {
  requestId?: string
  constructor(message: string, requestId?: string) {
    super(message)
    this.requestId = requestId
  }
}

// One correlation ID per browser tab ties its requests together in the API logs.
const correlationId = crypto.randomUUID()

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, { signal, headers: { 'X-Correlation-ID': correlationId } })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new ApiError('The API is not reachable. Check that the backend is running on port 8001.')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new ApiError(
      body?.error?.message ?? `The API returned status ${response.status}. Check that the backend is running.`,
      body?.error?.request_id ?? response.headers.get('X-Request-ID') ?? undefined,
    )
  }
  return response.json()
}

export interface Loaded<T> {
  data?: T
  error?: ApiError
  loading: boolean
  retry: () => void
}

/** Fetches `path`; keeps the previous data on screen while the next request runs. */
export function useApi<T>(path: string | null): Loaded<T> {
  const [state, setState] = useState<{ data?: T; error?: ApiError; loading: boolean }>({ loading: path !== null })
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (path === null) {
      setState({ loading: false })
      return
    }
    const controller = new AbortController()
    setState((previous) => ({ data: previous.data, loading: true }))
    getJson<T>(path, controller.signal)
      .then((data) => setState({ data, loading: false }))
      .catch((error: ApiError) => {
        if (!controller.signal.aborted) setState({ error, loading: false })
      })
    return () => controller.abort()
  }, [path, attempt])
  const retry = useCallback(() => setAttempt((value) => value + 1), [])
  return { ...state, retry }
}

export function query(values: Record<string, string | number | string[] | undefined | null>): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) {
    for (const item of Array.isArray(value) ? value : [value]) {
      if (item !== undefined && item !== null && item !== '') params.append(key, String(item))
    }
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}
