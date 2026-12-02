import { useEffect, useRef, useState } from 'react'
import { api, formatTime } from '../api.js'
import { LoadState, useResource } from '../components/DataState.jsx'
import { formatOrderMoney, orderStatusNames } from '../orders.js'
import { Pagination, usePage } from '../paging.jsx'

const emptyFilters = { status: '', start: '', end: '', product_id: '' }
const catalogOrder = new Intl.Collator('zh-TW', { numeric: true })
const nextSellerStatus = { pending: 'procured', procured: 'shipped' }

function customerLabel(id) {
  return id == null ? '無客戶關聯' : `#${id}`
}

async function loadProductOptions(signal) {
  const products = new Map()
  let offset = 0
  while (!signal.aborted) {
    const { items, total } = await api(`/products?limit=100&offset=${offset}`, { signal })
    for (const { id, name, sku } of items) products.set(id, { id, name, sku })
    offset += items.length
    if (offset >= total || items.length === 0) break
  }
  return [...products.values()].sort((first, second) =>
    catalogOrder.compare(first.name, second.name) || catalogOrder.compare(first.sku, second.sku)
  )
}

function useOrderProducts() {
  const [state, setState] = useState({ loading: true })
  const [version, setVersion] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setState({ loading: true })
    loadProductOptions(controller.signal)
      .then((items) => { if (!controller.signal.aborted) setState({ items }) })
      .catch((error) => { if (!controller.signal.aborted) setState({ error: error.message }) })
    return () => controller.abort()
  }, [version])

  return { ...state, retry: () => setVersion((value) => value + 1) }
}

function OrderStatusCell({ order, updating, onUpdate }) {
  const next = nextSellerStatus[order.status]
  return (
    <td>
      <div className="order-status-actions">
        <span className={`status ${order.status}`}>{orderStatusNames[order.status]}</span>
        {next && (
          <button type="button" className="text-button" disabled={updating !== null}
            aria-label={`將訂單 #${order.id} 標記為${orderStatusNames[next]}`}
            onClick={() => onUpdate(order.id, next)}>
            {updating === order.id ? '更新中…' : `標記${orderStatusNames[next]}`}
          </button>
        )}
      </div>
    </td>
  )
}

function CustomerDetails({ orderId, onClose }) {
  const dialog = useRef(null)
  const profile = useResource(`/orders/${orderId}/customer`)

  useEffect(() => {
    const element = dialog.current
    if (element && !element.open) element.showModal()
  }, [])

  return (
    <dialog ref={dialog} className="panel customer-data-dialog" aria-labelledby="customer-data-title" onClose={onClose}>
      <div className="panel-heading">
        <h2 id="customer-data-title">客戶基本資料</h2>
        <button type="button" onClick={() => dialog.current.close()}>關閉</button>
      </div>
      <div className="customer-data-body">
        <LoadState {...profile} />
        {profile.data && (
          <dl className="customer-identity">
            <div><dt>姓名</dt><dd>{profile.data.name}</dd></div>
            <div><dt>身分證字號</dt><dd>{profile.data.national_id}</dd></div>
            <div><dt>出生年月日</dt><dd><time dateTime={profile.data.birth_date}>{profile.data.birth_date}</time></dd></div>
          </dl>
        )}
      </div>
    </dialog>
  )
}

export function OrdersPage() {
  const [inputs, setInputs] = useState(emptyFilters)
  const [filters, setFilters] = useState(emptyFilters)
  const [offset, setOffset] = useState(0)
  const [filterError, setFilterError] = useState('')
  const [customerOrderId, setCustomerOrderId] = useState(null)
  const [updating, setUpdating] = useState(null)
  const [updateError, setUpdateError] = useState('')
  const [updateNotice, setUpdateNotice] = useState('')
  const [version, setVersion] = useState(0)
  const products = useOrderProducts()
  const { loading, data, error } = usePage('/orders', filters, offset, version)

  async function updateStatus(id, next) {
    setUpdating(id)
    setUpdateError('')
    setUpdateNotice('')
    try {
      const updated = await api(`/orders/${id}/status`, { method: 'PATCH', body: { status: next } })
      setUpdateNotice(`訂單 #${id} 已更新為「${orderStatusNames[updated.status]}」。`)
      setVersion((current) => current + 1)
    } catch (failure) {
      if (failure.status === 409 || failure.status === 404) {
        setUpdateError(`訂單 #${id} 已變更或不存在，請查看重新載入的列表。`)
        setVersion((current) => current + 1)
      } else {
        setUpdateError(`訂單 #${id} 更新失敗。${failure.message}`)
      }
    } finally {
      setUpdating(null)
    }
  }

  function applyFilters(event) {
    event.preventDefault()
    if (inputs.start && inputs.end && inputs.start >= inputs.end) {
      setFilterError('起始日必須早於截止日。')
      return
    }

    setFilterError('')
    setOffset(0)
    setFilters({
      status: inputs.status,
      product_id: inputs.product_id,
      start: inputs.start ? inputs.start + 'T00:00:00+08:00' : '',
      end: inputs.end ? inputs.end + 'T00:00:00+08:00' : '',
    })
  }

  const allProductsLabel = products.loading ? '載入商品中…' : '全部商品'

  return (
    <>
      <header className="page-heading">
        <div><h1>訂單查詢</h1><p>日期篩選使用台灣時間。</p></div>
      </header>
      <section className="panel data-panel">
        <form className="filter-form operation-filters" onSubmit={applyFilters}>
          <label>商品名稱
            <select name="product_id" value={inputs.product_id} disabled={!products.items?.length}
              onChange={(event) => setInputs({ ...inputs, product_id: event.target.value })}>
              <option value="">{allProductsLabel}</option>
              {products.items?.map((product) => (
                <option key={product.id} value={product.id}>{product.name} · {product.sku}</option>
              ))}
            </select>
          </label>
          <label>狀態
            <select name="status" value={inputs.status} onChange={(event) => setInputs({ ...inputs, status: event.target.value })}>
              <option value="">全部</option>
              {Object.entries(orderStatusNames).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label>起始日<input type="date" value={inputs.start} onChange={(event) => setInputs({ ...inputs, start: event.target.value })} /></label>
          <label>截止日（不含）<input type="date" value={inputs.end} onChange={(event) => setInputs({ ...inputs, end: event.target.value })} /></label>
          <button type="submit" className="primary">搜尋</button>
        </form>
        {products.error && (
          <div className="button-row order-result-stats">
            <p className="error" role="alert">商品清單載入失敗。{products.error}</p>
            <button type="button" onClick={products.retry}>重試</button>
          </div>
        )}
        {loading && <p role="status">載入訂單中…</p>}
        {(filterError || error) && <p className="error" role="alert">{filterError || error}</p>}
        {updateError && <p className="error" role="alert">{updateError}</p>}
        {updateNotice && <p role="status">{updateNotice}</p>}
        <div className="order-result-stats" role="status">
          {data && (
            <>
              <p className="order-result-count">符合條件的訂單共 <strong>{data.total.toLocaleString('zh-TW')} 筆</strong></p>
              <p className="order-result-revenue">總收入（已完成） <strong>{formatOrderMoney(data.revenue)}</strong></p>
            </>
          )}
        </div>
        {data && (
          <>
            <div className="table-wrap">
              <table aria-label="訂單列表">
                <thead><tr><th>訂單編號</th><th>客戶</th><th>訂單時間</th><th>狀態</th><th>商品</th></tr></thead>
                <tbody>
                  {data.items.map((order) => (
                    <tr key={order.id}>
                      <td>#{order.id}</td>
                      <td>
                        {order.customer_name ? (
                          <button type="button" className="text-button customer-name"
                            onClick={() => setCustomerOrderId(order.id)}>{order.customer_name}</button>
                        ) : customerLabel(order.customer_id)}
                      </td>
                      <td>{formatTime(order.ordered_at)}</td>
                      <OrderStatusCell order={order} updating={updating} onUpdate={updateStatus} />
                      <td className="order-product-name">
                        <ul className="order-products">
                          {order.items.map((item) => (
                            <li key={item.id}>{item.product.name} <span className="muted">× {item.quantity}</span></li>
                          ))}
                        </ul>
                      </td>
                    </tr>
                  ))}
                  {data.items.length === 0 && <tr><td colSpan="5">沒有符合條件的訂單。</td></tr>}
                </tbody>
              </table>
            </div>
            <Pagination page={data} showTotal={false} onChange={setOffset} />
          </>
        )}
      </section>
      {customerOrderId !== null && <CustomerDetails orderId={customerOrderId} onClose={() => setCustomerOrderId(null)} />}
    </>
  )
}
