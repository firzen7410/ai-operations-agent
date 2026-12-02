import { lazy, Suspense } from 'react'

const SellerWorkspace = lazy(() => import('./SellerWorkspace.jsx'))

export function SellerPage({ route, productRoute, logout, busy, error }) {
  const orders = route === '/seller/orders'

  return (
    <div className="seller-layout">
      <header className="app-header seller-header">
        <a className="wordmark" href="/seller">Daigou Desk <span className="seller-tag">賣家後台</span></a>
        <nav className="app-nav seller-nav" aria-label="賣家導覽">
          <a href="/seller" aria-current={orders ? undefined : productRoute ? 'location' : 'page'}>商品管理</a>
          <a href="/seller/orders" aria-current={orders ? 'page' : undefined}>訂單管理</a>
          <a href="/">返回商城</a>
          <button onClick={logout} disabled={busy}>登出</button>
        </nav>
      </header>
      <main className="workspace">
        {error && <p className="error" role="alert">{error}</p>}
        <Suspense fallback={<p className="data-notice" role="status">載入中…</p>}>
          <SellerWorkspace orders={orders} productRoute={productRoute} />
        </Suspense>
      </main>
    </div>
  )
}
