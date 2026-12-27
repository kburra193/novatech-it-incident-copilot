import { useCallback, useEffect, useState } from 'react'

export class ApiError extends Error {
  status: number
  requestId?: string
  constructor(message: string, status = 0, requestId?: string) {
    super(message)
    this.status = status
    this.requestId = requestId
  }
}

export interface Profile {
  id: number
  username: string
  full_name: string
  role: string
  role_name: string
  permissions: string[]
  all_teams: boolean
  teams: { id: number; name: string }[]
}
interface TokenResponse { access_token: string; user: Profile }

// One correlation ID per browser tab ties its requests together in the API logs.
const correlationId = crypto.randomUUID()

// The access token lives only in this variable: never in localStorage or a readable cookie.
let accessToken: string | null = null
let onSessionChange: (user: Profile | null) => void = () => {}
export const watchSession = (listener: (user: Profile | null) => void) => { onSessionChange = listener }

async function send(path: string, init: RequestInit): Promise<Response> {
  const headers = new Headers(init.headers)
  headers.set('X-Correlation-ID', correlationId)
  headers.set('X-Requested-With', 'novatech-web')
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`)
  try {
    return await fetch(`/api/v1${path}`, { ...init, headers })
  } catch (error) {
    if (init.signal?.aborted) throw error
    throw new ApiError('The API is not reachable. Check that the backend is running on port 8001.')
  }
}

async function failure(response: Response): Promise<ApiError> {
  const body = await response.json().catch(() => null)
  const details: { field: string; problem: string }[] | undefined = body?.error?.details
  const extra = Array.isArray(details) ? ` ${details.map((d) => `${d.field.replace('body.', '')}: ${d.problem}`).join('. ')}` : ''
  return new ApiError(
    (body?.error?.message ?? `The API returned status ${response.status}. Check that the backend is running.`) + extra,
    response.status,
    body?.error?.request_id ?? response.headers.get('X-Request-ID') ?? undefined,
  )
}

let refreshing: Promise<boolean> | null = null

/** Exchanges the HttpOnly refresh cookie for a new access token. */
export function refreshSession(): Promise<boolean> {
  // One refresh at a time, across tabs too: each refresh token works only once.
  refreshing ??= navigator.locks
    .request('novatech-refresh', async () => {
      const response = await send('/auth/refresh', { method: 'POST' })
      if (response.status === 401) {
        accessToken = null
        return false
      }
      if (!response.ok) throw await failure(response)
      const body: TokenResponse = await response.json()
      accessToken = body.access_token
      onSessionChange(body.user)
      return true
    })
    .finally(() => { refreshing = null })
  return refreshing
}

export async function request<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, ...options } = init
  if (json !== undefined) {
    options.body = JSON.stringify(json)
    options.headers = { 'Content-Type': 'application/json' }
  }
  let response = await send(path, options)
  if (response.status === 401 && !path.startsWith('/auth/login')) {
    if (await refreshSession()) response = await send(path, options)
    if (response.status === 401) {
      accessToken = null
      onSessionChange(null)
    }
  }
  if (!response.ok) throw await failure(response)
  return (response.status === 204 ? undefined : await response.json()) as T
}

export async function login(username: string, password: string): Promise<void> {
  const body = await request<TokenResponse>('/auth/login', { method: 'POST', json: { username, password } })
  accessToken = body.access_token
  onSessionChange(body.user)
}

export async function logout(): Promise<void> {
  try {
    await request('/auth/logout', { method: 'POST' })
  } finally {
    accessToken = null
  }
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
    request<T>(path, { signal: controller.signal })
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
