let csrfToken = null

export function setCsrfToken(token) {
  csrfToken = token
}

export async function api(path, { method = 'GET', body, signal, headers: extraHeaders } = {}) {
  const requestToken = csrfToken
  const headers = { ...extraHeaders }
  const binary = body instanceof Blob
  if (body !== undefined) headers['Content-Type'] = binary ? 'application/octet-stream' : 'application/json'
  if (requestToken && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    headers['X-CSRF-Token'] = requestToken
  }
  const response = await fetch('/api' + path, {
    method,
    signal,
    headers,
    body: body === undefined || binary ? body : JSON.stringify(body),
  })

  if (!response.ok) {
    if (response.status === 401 && requestToken && requestToken === csrfToken && !path.startsWith('/auth/')) {
      window.dispatchEvent(new Event('ops-session-expired'))
    }
    const { detail } = await response.json().catch(() => ({}))
    const message = typeof detail === 'string' ? detail : detail?.message ?? detail?.[0]?.msg
    const error = new Error(message || `API 請求失敗（HTTP ${response.status}）。`)
    error.status = response.status
    error.detail = detail
    throw error
  }
  return response.status === 204 ? null : response.json()
}

export const dateTime = new Intl.DateTimeFormat('zh-TW', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'Asia/Taipei',
})

export function formatTime(value) {
  return value ? dateTime.format(new Date(value)) : '—'
}
