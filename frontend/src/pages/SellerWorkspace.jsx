import { OrdersPage } from './Orders.jsx'
import { ProductManagementDetail, ProductsPage } from './Products.jsx'

export default function SellerWorkspace({ orders, productRoute }) {
  if (orders) return <OrdersPage />
  if (productRoute) return <ProductManagementDetail key={productRoute} productId={productRoute === 'new' ? null : productRoute} />
  return <ProductsPage />
}
