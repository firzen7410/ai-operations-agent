import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { AccountAccess } from './components/AccountAccess.jsx'
import { AgentPage } from './pages/Agent.jsx'
import { DashboardPage } from './pages/Dashboard.jsx'
import { ForecastsPage } from './pages/Forecasts.jsx'
import { ProductsPage } from './pages/Products.jsx'
import { OrdersPage } from './pages/Orders.jsx'
import { ReportsPage } from './pages/Reports.jsx'
import { ShopPage } from './pages/Shop.jsx'
import './styles.css'

const views = [
  { path: '/', icon: '▤', label: '營運總覽' },
  { path: '/forecasts', icon: '⌁', label: '銷量預測' },
  { path: '/agent', icon: '✦', label: 'AI 執行中心' },
  { path: '/reports', icon: '▱', label: '營運報告' },
  { path: '/products', icon: '▦', label: '商品管理' },
  { path: '/orders', icon: '≡', label: '訂單查詢' },
]

function currentLocation() {
  return window.location.pathname + window.location.search
}

function OperationsApp({ logout, busy, error }) {
  const [location, setLocation] = useState(currentLocation)
  const url = new URL(location, window.location.origin)
  const pathname = url.pathname.replace(/\/$/, '') || '/'
  const page = views.some((view) => view.path === pathname) ? pathname : '/'
  const sku = url.searchParams.get('sku') ?? ''

  useEffect(() => {
    const syncLocation = () => setLocation(currentLocation())
    window.addEventListener('popstate', syncLocation)
    return () => window.removeEventListener('popstate', syncLocation)
  }, [])

  function navigate(event) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    const link = event.currentTarget
    const destination = link.pathname + link.search
    event.preventDefault()
    if (location === destination) return
    window.history.pushState(null, '', destination)
    setLocation(destination)
    window.scrollTo(0, 0)
  }

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">✦</span>
          <div>電商 AI Agent 管理系統</div>
        </div>
        <nav aria-label="主要導覽">
          {views.map(({ path, icon, label }) => (
            <a
              key={path}
              href={path}
              aria-current={page === path ? 'page' : undefined}
              className={page === path ? 'nav-link active' : 'nav-link'}
              onClick={navigate}
            >
              <span aria-hidden="true">{icon}</span>{label}
            </a>
          ))}
          <a href="/shop" className="nav-link">客戶商城</a>
        </nav>
        <button className="account-logout" onClick={logout} disabled={busy}>登出</button>
      </aside>
      <main className="workspace">
        {error && <p className="error" role="alert">{error}</p>}
        {page === '/' && <DashboardPage onNavigate={navigate} />}
        {page === '/forecasts' && <ForecastsPage />}
        <div hidden={page !== '/agent'}><AgentPage active={page === '/agent'} /></div>
        {page === '/reports' && <ReportsPage />}
        {page === '/products' && <ProductsPage key={sku} initialSku={sku} />}
        {page === '/orders' && <OrdersPage />}
      </main>
    </div>
  )
}

const publicShop = /^\/shop(?:\/|$)/.test(window.location.pathname)
createRoot(document.getElementById('root')).render(
  <StrictMode>
    {publicShop ? <ShopPage /> : <AccountAccess>{(account) => <OperationsApp {...account} />}</AccountAccess>}
  </StrictMode>,
)
