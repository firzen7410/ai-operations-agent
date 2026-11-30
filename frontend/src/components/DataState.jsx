import { useEffect, useState } from 'react'
import { api } from '../api.js'

export function useResource(path) {
  const [state, setState] = useState({ path, loading: Boolean(path) })
  const [version, setVersion] = useState(0)
  useEffect(() => {
    if (!path) return undefined
    const controller = new AbortController()
    setState({ path, loading: true })
    api(path, { signal: controller.signal }).then((data) => {
      if (!controller.signal.aborted) setState({ path, data })
    }).catch((error) => {
      if (!controller.signal.aborted) setState({ path, error: error.message, status: error.status })
    })
    return () => controller.abort()
  }, [path, version])

  return {
    ...(state.path === path ? state : { loading: Boolean(path) }),
    retry: () => setVersion((value) => value + 1),
  }
}

export function LoadState({ loading, error, retry }) {
  if (loading) return <p className="dashboard-notice" role="status">載入中…</p>
  if (error) return (
    <div className="dashboard-notice">
      <p className="error" role="alert">{error}</p>
      {retry && <button type="button" onClick={retry}>重試</button>}
    </div>
  )
  return null
}
