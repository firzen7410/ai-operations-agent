import { useRef, useState } from 'react'
import { maxQuantity, validQuantity } from '../cart.js'
import { formatOrderMoney } from '../orders.js'
import { CustomerAccountPrompt, customerLoginUrl } from './AccountAccess.jsx'
import { postCheckout, readAttempt, saveAttempt } from './ShopCheckout.jsx'

function lineTotal(item) {
  return Math.round(Number(item.expected_unit_price) * 100) * Number(item.quantity)
}

function CartItems({ items, cart, locked }) {
  const valid = items.every(({ quantity }) => validQuantity(quantity))
  const total = valid ? items.reduce((sum, item) => sum + lineTotal(item), 0) / 100 : null
  return (
    <>
      <ul className="cart-items" aria-label="購物車品項">
        {items.map((item) => (
          <li className="cart-item" key={item.lineId}>
            <div>
              <a href={`/shop/products/${item.product_id}`}>{item.name}</a>
              <p className="muted">單價 $ {formatOrderMoney(item.expected_unit_price)}</p>
            </div>
            <label>數量
              <input type="number" min="1" max={maxQuantity} step="1" required
                value={item.quantity} disabled={locked}
                aria-label={`${item.name}的數量`}
                onChange={(event) => cart.setQuantity(item.lineId, event.target.value)} />
            </label>
            <p className="cart-subtotal">
              {validQuantity(item.quantity) ? `$ ${formatOrderMoney(lineTotal(item) / 100)}` : '—'}
            </p>
            <button type="button" className="text-button" disabled={locked} onClick={() => cart.remove(item.lineId)}
              aria-label={`移除${item.name}`}>移除</button>
          </li>
        ))}
      </ul>
      {total === null
        ? <p role="status" className="error">請將每項商品的數量填為 1 到 10,000。</p>
        : <p className="cart-total">訂單總額 <strong>$ {formatOrderMoney(total)}</strong></p>}
    </>
  )
}

function CartCheckout({ cart, accountId }) {
  const storageKey = `daigou.cart.checkout.${accountId}`
  const [attempt, setAttempt] = useState(() => readAttempt(storageKey))
  const [receipt, setReceipt] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [priceChanged, setPriceChanged] = useState(false)
  const submitting = useRef(false)
  const items = attempt?.items ?? cart.items
  const valid = items.length > 0 && items.every(({ quantity }) => validQuantity(quantity))

  function remember(value) {
    setAttempt(value)
    saveAttempt(storageKey, value)
  }

  async function checkout(event) {
    event.preventDefault()
    if (!valid || submitting.current) return
    submitting.current = true
    setBusy(true)
    setError('')
    try {
      const pending = attempt ?? { key: crypto.randomUUID(), items }
      remember(pending)
      const order = await postCheckout(pending.key, pending.items.map(({ product_id, quantity, expected_unit_price }) => ({
        product_id, quantity: Number(quantity), expected_unit_price,
      })))
      cart.removeOrdered(pending.items)
      remember(null)
      setPriceChanged(false)
      setReceipt(order)
    } catch (failure) {
      const changes = failure.detail?.code === 'price_changed' ? failure.detail.items : null
      if (changes?.length) {
        cart.updatePrices(changes)
        remember(null)
        setPriceChanged(true)
      } else if (!failure.status || failure.status >= 500 || [401, 403, 408, 429].includes(failure.status)) {
        setError('暫時無法確認下單結果。請重試送出原訂單，或到我的訂單查看。')
      } else {
        remember(null)
        setError([404, 409].includes(failure.status) ? '購物車內有商品目前無法下單，請檢查品項後再送出。' : failure.message)
      }
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  return (
    <>
      {receipt && (
        <section className="panel shop-checkout" aria-label="下單結果">
          <p role="status">訂單 #{receipt.id} 已建立，總額 $ {formatOrderMoney(receipt.total)}。</p>
          <div className="button-row">
            <a className="action-link" href={`/shop/orders/${receipt.id}`}>查看訂單</a>
            <a className="action-link" href="/#catalog">繼續逛商城</a>
          </div>
        </section>
      )}
      {items.length > 0 ? (
        <form className="panel shop-checkout" onSubmit={checkout} aria-busy={busy}>
          <CartItems items={items} cart={cart} locked={busy || Boolean(attempt)} />
          {priceChanged && <p role="status">有商品已改價。請確認新價格與總額後再送出。</p>}
          {error && <p role="alert" className="error">{error}</p>}
          <button className="primary" disabled={!valid || busy}>
            {busy ? '送出中…' : attempt ? '重試送出' : priceChanged ? '確認新價格並下單' : '送出訂單'}
          </button>
        </form>
      ) : !receipt && <EmptyCart />}
    </>
  )
}

function EmptyCart() {
  return <div className="shop-empty"><p>購物車目前沒有商品。</p><a className="action-link" href="/#catalog">瀏覽商品</a></div>
}

export function ShopCart({ access, cart }) {
  const account = access.session?.account
  return (
    <div className="shop-cart">
      <h1>購物車</h1>
      {account?.role === 'customer' && access.session.customer_registered ? (
        <CartCheckout key={account.id} cart={cart} accountId={account.id} />
      ) : (
        <section className="panel shop-checkout shop-customer-auth">
          <p>請登入客戶帳號後使用購物車。</p>
          <CustomerAccountPrompt access={access} />
        </section>
      )}
    </div>
  )
}

export function AddToCart({ product, canOrder, cart, accountId }) {
  const [quantity, setQuantity] = useState('1')
  const [message, setMessage] = useState('')
  const [added, setAdded] = useState(false)
  if (product.fulfillment_type === 'in_stock') return <p>現貨商品目前僅供瀏覽。</p>
  if (!canOrder) return <p>目前停止接單。</p>
  const pending = accountId && readAttempt(`daigou.cart.checkout.${accountId}`)
  if (pending) return <p><a href="/shop/cart">前往購物車確認上次的訂單結果</a></p>

  const valid = validQuantity(quantity)

  function add(event) {
    event.preventDefault()
    if (!valid) return
    if (!accountId) {
      setAdded(false)
      setMessage('請先登入或註冊客戶帳號，再將商品加入購物車。')
      return
    }
    const error = cart.add(product, quantity)
    setAdded(!error)
    setMessage(error || `已加入 ${Number(quantity)} 件商品。`)
  }

  return (
    <form className="shop-add-to-cart" onSubmit={add}>
      <div className="shop-add-to-cart-controls">
        <label>數量
          <input type="number" inputMode="numeric" min="1" max={maxQuantity} step="1" required
            value={quantity} aria-invalid={!valid} aria-describedby={valid ? undefined : 'add-to-cart-quantity-error'}
            onChange={(event) => { setQuantity(event.target.value); setMessage('') }} />
        </label>
        <button type="submit" className="primary" disabled={!valid}>加入購物車</button>
      </div>
      {!valid && <p id="add-to-cart-quantity-error" className="error">請輸入 1 到 10,000 的整數。</p>}
      {message && (
        <p role={added ? 'status' : 'alert'} className={added ? undefined : 'error'}>
          {message}{' '}
          {added && <a href="/shop/cart">前往購物車</a>}
          {!accountId && <a href={customerLoginUrl()}>前往登入或註冊</a>}
        </p>
      )}
    </form>
  )
}
