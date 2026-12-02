import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { AccountAccess, useAccountSession } from './components/AccountAccess.jsx'
import { NavigationProvider, useNavigation } from './navigation.jsx'
import { SellerPage } from './pages/Seller.jsx'
import { ShopPage } from './pages/Shop.jsx'
import './styles.css'

function App() {
  const { location } = useNavigation()
  const access = useAccountSession()
  const route = location.pathname.replace(/\/$/, '') || '/'
  const productRoute = route.match(/^\/seller\/products\/(new|\d+)$/)?.[1]
  const seller = route === '/seller' || route === '/seller/orders' || Boolean(productRoute)
  if (!seller) return <ShopPage route={route} access={access} />
  return (
    <AccountAccess access={access}>
      <SellerPage {...access} route={route} productRoute={productRoute} />
    </AccountAccess>
  )
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <NavigationProvider><App /></NavigationProvider>
  </StrictMode>,
)
