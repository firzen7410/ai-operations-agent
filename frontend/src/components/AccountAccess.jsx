import { useEffect, useState } from 'react'
import { api, setCsrfToken } from '../api.js'

export function AccountAccess({ children }) {
  const [session, setSession] = useState(null)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    api('/auth/session', { signal: controller.signal }).then((data) => {
      if (controller.signal.aborted) return
      setCsrfToken(data.csrf_token)
      setSession(data)
    }).catch((error) => {
      if (!controller.signal.aborted) setError(error.message)
    })
    return () => controller.abort()
  }, [retry])

  useEffect(() => {
    function expire() {
      setCsrfToken(null)
      setSession((current) => ({ ...current, account: null, csrf_token: null }))
      setError('登入已失效，請重新登入。')
    }

    window.addEventListener('ops-session-expired', expire)
    return () => window.removeEventListener('ops-session-expired', expire)
  }, [])

  async function login(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const data = await api('/auth/dev-login', { method: 'POST', body: { code: code.trim() } })
      setCsrfToken(data.csrf_token)
      setSession(data)
    } catch (error) {
      setError(error.message)
    } finally {
      setCode('')
      setBusy(false)
    }
  }

  async function logout() {
    setBusy(true)
    setError('')
    try {
      await api('/auth/logout', { method: 'POST' })
      setCsrfToken(null)
      setSession((current) => ({ ...current, account: null, csrf_token: null }))
    } catch (error) {
      setError(error.message)
    } finally {
      setBusy(false)
    }
  }

  if (session?.account?.role === 'admin') {
    return children({ logout, busy, error })
  }

  return (
    <main className="panel account-access" aria-busy={busy}>
      <h1>營運後台</h1>
      <a href="/shop">前往客戶商城</a>
      {error && <p className="error" role="alert">{error}</p>}
      {!session && (error ? (
        <button onClick={() => { setError(''); setRetry((count) => count + 1) }}>重試</button>
      ) : <p role="status">確認登入狀態中…</p>)}
      {session?.account && (
        <>
          <p>此帳號需要管理權限才能進入後台。</p>
          <button onClick={logout} disabled={busy}>登出</button>
        </>
      )}
      {session && !session.account && (session.dev_login_enabled ? (
        <form onSubmit={login}>
          <label>
            本機登入碼
            <input
              type="password" autoComplete="off" value={code} maxLength={43}
              onChange={(event) => setCode(event.target.value)} required
            />
          </label>
          <button className="primary" disabled={busy}>{busy ? '登入中…' : '登入'}</button>
        </form>
      ) : <p>目前未開放登入。</p>)}
    </main>
  )
}
