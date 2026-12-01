import { useEffect, useState } from 'react'
import { api, formatTime } from '../api.js'
import { formatOrderMoney, orderStatusNames } from '../orders.js'
import { Pagination, usePage } from '../paging.jsx'

const emptyFilters = { status: '', start: '', end: '', product_id: '' }
const catalogOrder = new Intl.Collator('zh-TW', { numeric: true })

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

function OrderDetail({ id, onClose }) {
  const [state, setState] = useState({ loading: true })

  useEffect(() => {
    const controller = new AbortController()
    api(`/orders/${id}`, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setState({ data }) })
      .catch((error) => { if (!controller.signal.aborted) setState({ error: error.message }) })

    return () => controller.abort()
  }, [id])

  return (
    <section className="panel order-detail">
      <div className="panel-heading"><h2>訂單 #{id} 明細</h2><button type="button" onClick={onClose}>關閉</button></div>
      {state.loading && <p role="status">載入明細中…</p>}
      {state.error && <p className="error" role="alert">{state.error}</p>}
      {state.data && (
        <>
          <p className="order-result-stats">客戶帳號 {customerLabel(state.data.customer_id)}</p>
          <div className="table-wrap">
            <table aria-label="訂單明細">
              <thead><tr><th>商品名稱</th><th>商品 ID</th><th>數量</th><th>成交單價</th></tr></thead>
              <tbody>
                {state.data.items.map((item) => (
                  <tr key={item.id}>
                    <td className="order-product-name">
                      {item.product.name}
                      <small className="muted">{item.product.sku}</small>
                    </td>
                    <td>{item.product_id}</td><td>{item.quantity}</td><td>{item.unit_price}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  )
}

export function OrdersPage() {
  const [inputs, setInputs] = useState(emptyFilters)
  const [filters, setFilters] = useState(emptyFilters)
  const [offset, setOffset] = useState(0)
  const [selected, setSelected] = useState(null)
  const [filterError, setFilterError] = useState('')
  const products = useOrderProducts()
  const { loading, data, error } = usePage('/orders', filters, offset)

  function applyFilters(event) {
    event.preventDefault()
    if (inputs.start && inputs.end && inputs.start >= inputs.end) {
      setFilterError('起始日必須早於截止日。')
      return
    }

    setFilterError('')
    setOffset(0)
    setSelected(null)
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
      <header className="page-heading"><h1>訂單查詢</h1><p>依商品、狀態和日期篩選，日期使用台灣時間。</p></header>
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
                <thead><tr><th>訂單編號</th><th>客戶帳號</th><th>訂單時間</th><th>狀態</th><th>商品</th><th>明細</th></tr></thead>
                <tbody>
                  {data.items.map((order) => (
                    <tr key={order.id}>
                      <td>#{order.id}</td><td>{customerLabel(order.customer_id)}</td><td>{formatTime(order.ordered_at)}</td>
                      <td><span className={`status ${order.status}`}>{orderStatusNames[order.status]}</span></td>
                      <td className="order-product-name">
                        <ul className="order-products">
                          {order.items.map((item) => (
                            <li key={item.id}>{item.product.name} <span className="muted">× {item.quantity}</span></li>
                          ))}
                        </ul>
                      </td>
                      <td><button type="button" className="text-button" onClick={() => setSelected(order.id)}>查看</button></td>
                    </tr>
                  ))}
                  {data.items.length === 0 && <tr><td colSpan="6">沒有符合條件的訂單。</td></tr>}
                </tbody>
              </table>
            </div>
            <Pagination page={data} showTotal={false} onChange={(next) => { setOffset(next); setSelected(null) }} />
          </>
        )}
      </section>
      {selected !== null && <OrderDetail key={selected} id={selected} onClose={() => setSelected(null)} />}
    </>
  )
}
