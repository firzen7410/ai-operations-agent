import { useEffect, useState } from 'react'
import { api, setCsrfToken } from '../api.js'
import { useNavigation } from '../navigation.jsx'

export function useAccountSession() {
  const [session, setSession] = useState(null)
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
      setSession((current) => ({ ...current, account: null, csrf_token: null, customer_registered: false }))
      setError('登入已失效，請重新登入。')
    }

    function restore(event) {
      if (event.persisted) window.location.reload()
    }

    window.addEventListener('ops-session-expired', expire)
    window.addEventListener('pageshow', restore)
    return () => {
      window.removeEventListener('ops-session-expired', expire)
      window.removeEventListener('pageshow', restore)
    }
  }, [])

  async function signIn(path, body) {
    setBusy(true)
    setError('')
    try {
      const data = await api(path, { method: 'POST', body })
      setCsrfToken(data.csrf_token)
      setSession(data)
    } catch (error) {
      setError(error.message)
    } finally {
      setBusy(false)
    }
  }

  async function logout() {
    setBusy(true)
    setError('')
    try {
      await api('/auth/logout', { method: 'POST' })
      setCsrfToken(null)
      setSession((current) => ({ ...current, account: null, csrf_token: null, customer_registered: false }))
    } catch (error) {
      setError(error.message)
    } finally {
      setBusy(false)
    }
  }

  return {
    session, busy, error, logout,
    login: (code) => signIn('/auth/dev-login', { code: code.trim() }),
    customerSignIn: (data, registering) => signIn(registering ? '/auth/customer/register' : '/auth/customer/login', data),
    clearError: () => setError(''),
    retry: () => { setError(''); setRetry((count) => count + 1) },
  }
}

export function customerLoginUrl() {
  const returnTo = window.location.pathname + window.location.search
  return `/shop/login?${new URLSearchParams({ returnTo })}`
}

export function CustomerAccountPrompt({ access }) {
  const [register, setRegister] = useState(false)
  const { session, busy, error, clearError, customerSignIn } = access
  const account = session?.account
  if (!session || account?.role === 'admin') {
    return <AccountPrompt access={access} wrongRole="請先登出賣家帳號，再登入客戶帳號。" />
  }

  const needsProfile = account?.role === 'customer' && !session.customer_registered
  const registering = register || needsProfile

  function submit(event) {
    event.preventDefault()
    if (busy) return
    customerSignIn(Object.fromEntries(new FormData(event.currentTarget)), registering)
  }

  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      <form key={registering ? 'register' : 'login'} method="post" onSubmit={submit} aria-busy={busy}>
        {registering && (
          <>
            <p>姓名、身分證字號及出生年月日會提供給賣家核對訂單身分。</p>
            <label>姓名<input name="name" autoComplete="name" maxLength={100} required /></label>
            <label>身分證字號<input name="national_id" autoComplete="off" autoCapitalize="characters"
              spellCheck={false} maxLength={10} pattern="[A-Za-z][12][0-9]{8}" required />
              <span className="muted">1 個英文字母加 9 位數字，第 2 碼為 1 或 2</span>
            </label>
            <label>出生年月日<input type="date" name="birth_date" autoComplete="bday" required /></label>
          </>
        )}
        <label>電子郵件<input type="email" name="email" autoComplete="username" maxLength={254} required /></label>
        <label>密碼
          <input type="password" name="password" autoComplete={registering ? 'new-password' : 'current-password'}
            minLength={registering ? 15 : undefined} maxLength={128} required />
          {registering && <span className="muted">至少 15 個字元</span>}
        </label>
        <button type="submit" className="primary" disabled={busy}>
          {busy ? '處理中…' : registering ? '註冊並登入' : '登入'}
        </button>
      </form>
      {!needsProfile && (
        <button type="button" className="text-button" disabled={busy} onClick={() => { clearError(); setRegister(!register) }}>
          {registering ? '已有帳號，前往登入' : '建立客戶帳號'}
        </button>
      )}
    </>
  )
}

function LocalSignIn({ login, busy }) {
  const [code, setCode] = useState('')
  return (
    <form onSubmit={(event) => { event.preventDefault(); login(code); setCode('') }}>
      <label>
        本機登入碼
        <input
          type="password" autoComplete="off" value={code} maxLength={43} disabled={busy}
          onChange={(event) => setCode(event.target.value)} required
        />
      </label>
      <button className="primary" disabled={busy}>{busy ? '登入中…' : '登入'}</button>
    </form>
  )
}

export function AccountPrompt({ access, wrongRole }) {
  const { session, busy, error, login, logout, retry } = access
  return (
    <>
      {error && <p className="error" role="alert">{error}</p>}
      {!session && (error ? (
        <button onClick={retry}>重試</button>
      ) : <p role="status">確認登入狀態中…</p>)}
      {session?.account && (
        <>
          <p>{wrongRole}</p>
          <button onClick={logout} disabled={busy}>登出</button>
        </>
      )}
      {session && !session.account && (session.dev_login_enabled ? (
        <LocalSignIn login={login} busy={busy} />
      ) : <p>目前未開放登入。</p>)}
    </>
  )
}

export function AuthScreen({ title, busy, children }) {
  return (
    <main className="auth-screen">
      <a className="wordmark" href="/" aria-label="Daigou Desk，返回商城">Daigou Desk</a>
      <section className="panel auth-card" aria-labelledby="auth-title" aria-busy={busy}>
        <h1 id="auth-title">{title}</h1>
        {children}
      </section>
      <a className="action-link" href="/">返回商城</a>
    </main>
  )
}

export function AccountAccess({ access, children }) {
  const { navigate } = useNavigation()
  const role = access.session?.account?.role

  useEffect(() => {
    if (role === 'customer') navigate('/', { replace: true })
  }, [navigate, role])

  if (role === 'admin') return children
  if (role === 'customer' || (!access.session && !access.error)) {
    return (
      <main className="workspace">
        <p className="data-notice" role="status">{role === 'customer' ? '正在前往商城…' : '確認登入狀態中…'}</p>
      </main>
    )
  }

  return (
    <AuthScreen title="賣家登入" busy={access.busy}>
      <AccountPrompt access={access} wrongRole="此帳號需要管理權限才能進入後台。" />
    </AuthScreen>
  )
}
