import { useRef, useState } from 'react'
import { api } from '../api.js'
import { formatOrderMoney } from '../orders.js'
import { CustomerAccountPrompt } from './AccountAccess.jsx'

export function readAttempt(storageKey) {
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey))
    return saved?.key && (saved.item || saved.items?.length) ? saved : null
  } catch {
    return null
  }
}

export function saveAttempt(storageKey, attempt) {
  try {
    if (attempt) sessionStorage.setItem(storageKey, JSON.stringify(attempt))
    else sessionStorage.removeItem(storageKey)
  } catch {
    // Keep the in-memory attempt when browser storage is disabled.
  }
}

export function postCheckout(key, items) {
  return api('/shop/orders', {
    method: 'POST',
    headers: { 'Idempotency-Key': key },
    body: { items },
    signal: AbortSignal.timeout(15_000),
  })
}

export function pendingProductCheckout(accountId, productId) {
  return Boolean(readAttempt(`daigou.checkout.${accountId}.${productId}`)?.item)
}

function CheckoutForm({ product, canOrder, accountId }) {
  const storageKey = `daigou.checkout.${accountId}.${product.id}`
  const [attempt, setAttempt] = useState(() => readAttempt(storageKey))
  const [quantity, setQuantity] = useState(() => String(attempt?.item.quantity ?? 1))
  const [price, setPrice] = useState(attempt?.item.expected_unit_price ?? product.price)
  const [newPrice, setNewPrice] = useState(false)
  const [receipt, setReceipt] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submitting = useRef(false)
  const units = Number(quantity)
  const validQuantity = Number.isInteger(units) && units >= 1 && units <= 10_000

  function remember(value) {
    setAttempt(value)
    saveAttempt(storageKey, value)
  }

  async function submit(event) {
    event.preventDefault()
    if (submitting.current || !validQuantity) return
    submitting.current = true
    setBusy(true)
    setError('')
    try {
      const pending = attempt ?? {
        key: crypto.randomUUID(),
        item: { product_id: product.id, quantity: units, expected_unit_price: price },
      }
      remember(pending)
      const order = await postCheckout(pending.key, [pending.item])
      remember(null)
      setReceipt(order)
    } catch (failure) {
      const revised = failure.detail?.code === 'price_changed'
        ? failure.detail.items?.find((item) => item.product_id === product.id)
        : null
      if (revised) {
        remember(null)
        setPrice(revised.current_unit_price)
        setNewPrice(true)
      } else if (!failure.status || failure.status >= 500 || [401, 403, 408, 429].includes(failure.status)) {
        setError('暫時無法確認下單結果。請重試送出原訂單，或到我的訂單查看。')
      } else {
        remember(null)
        setError(failure.status === 404 ? '此商品目前無法下單。' : failure.message)
      }
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  if (receipt) return (
    <section className="panel shop-checkout" aria-label="下單結果">
      <p role="status">訂單 #{receipt.id} 已建立，總額 {formatOrderMoney(receipt.total)}。</p>
      <a className="action-link" href={`/shop/orders/${receipt.id}`}>查看訂單</a>
    </section>
  )

  if (!canOrder && !attempt) return <p>目前停止接單。</p>

  const total = Math.round(Number(price) * 100) * units / 100
  return (
    <form className="panel shop-checkout" onSubmit={submit} aria-busy={busy}>
      <label>數量
        <input type="number" name="quantity" min="1" max="10000" step="1" required
          value={quantity} disabled={busy || Boolean(attempt)} onChange={(event) => setQuantity(event.target.value)} />
      </label>
      <p>確認單價 {formatOrderMoney(price)}</p>
      {validQuantity && <p>訂單總額 <strong>{formatOrderMoney(total)}</strong></p>}
      {newPrice && <p role="status">商品已改價。請確認新單價和總額後再送出。</p>}
      {error && <p role="alert" className="error">{error}</p>}
      <button className="primary" disabled={!validQuantity || busy}>
        {busy ? '送出中…' : attempt ? '重試送出' : newPrice ? '確認新價格並下單' : '送出訂單'}
      </button>
    </form>
  )
}

export function ShopCheckout({ product, canOrder, access }) {
  const account = access.session?.account
  if (account?.role === 'customer' && access.session.customer_registered) {
    return <CheckoutForm key={account.id} product={product} canOrder={canOrder} accountId={account.id} />
  }
  if (!canOrder) return <p>目前停止接單。</p>
  return (
    <section className="panel shop-checkout" aria-label="登入以繼續下單">
      <h2>登入以繼續下單</h2>
      <CustomerAccountPrompt access={access} />
    </section>
  )
}
