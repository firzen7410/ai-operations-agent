import { useState } from 'react'
import { formatTime } from '../api.js'
import { formatOrderMoney, orderStatusNames } from '../orders.js'
import { Pagination, usePage } from '../paging.jsx'
import { CustomerAccountPrompt } from './AccountAccess.jsx'
import { LoadState, useResource } from './DataState.jsx'

const emptyFilters = {}

function OrderHistory() {
  const [offset, setOffset] = useState(0)
  const page = usePage('/shop/orders', emptyFilters, offset)

  return (
    <>
      <h1>我的訂單</h1>
      <LoadState {...page} />
      {page.data && (
        <section className="panel data-panel">
          {page.data.items.length ? (
            <div className="table-wrap">
              <table aria-label="我的訂單">
                <thead><tr><th>訂單編號</th><th>時間</th><th>狀態</th><th>總額</th></tr></thead>
                <tbody>
                  {page.data.items.map((order) => (
                    <tr key={order.id}>
                      <td><a href={`/shop/orders/${order.id}`}>#{order.id}</a></td>
                      <td>{formatTime(order.ordered_at)}</td>
                      <td><span className={`status ${order.status}`}>{orderStatusNames[order.status]}</span></td>
                      <td>{formatOrderMoney(order.total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p>目前沒有訂單。</p>}
          {(page.data.total > page.data.limit || offset > 0) && <Pagination page={page.data} onChange={setOffset} />}
        </section>
      )}
    </>
  )
}

function OrderDetail({ orderId }) {
  const order = useResource(orderId ? `/shop/orders/${orderId}` : null)
  const missing = !orderId || order.status === 404
  const data = order.data

  return (
    <>
      <a className="action-link shop-back" href="/shop/orders">返回我的訂單</a>
      {missing ? <h1 className="shop-empty">找不到這筆訂單</h1> : <LoadState {...order} />}
      {data && (
        <>
          <h1>訂單 #{data.id}</h1>
          <section className="panel data-panel">
            <div className="shop-order-facts">
              <span>{formatTime(data.ordered_at)}</span>
              <span className={`status ${data.status}`}>{orderStatusNames[data.status]}</span>
            </div>
            <div className="table-wrap">
              <table aria-label="訂單明細">
                <thead><tr><th>商品</th><th>數量</th><th>成交單價</th></tr></thead>
                <tbody>
                  {data.items.map((item) => (
                    <tr key={item.id}>
                      <td>{item.product.name}</td><td>{item.quantity}</td><td>{formatOrderMoney(item.unit_price)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="shop-order-total">訂單總額 <strong>{formatOrderMoney(data.total)}</strong></p>
          </section>
        </>
      )}
    </>
  )
}

export function ShopOrders({ access, orderId }) {
  const account = access.session?.account
  if (account?.role !== 'customer') return (
    <div className="panel shop-checkout">
      <h1>我的訂單</h1>
      <p>請登入客戶帳號查看訂單。</p>
      <CustomerAccountPrompt access={access} />
    </div>
  )

  return (
    <div className="shop-orders" key={account.id}>
      {orderId == null ? <OrderHistory /> : <OrderDetail orderId={orderId} />}
    </div>
  )
}
