import { useEffect, useState } from 'react'

const cartKey = 'daigou.cart'
export const maxCartItems = 100
export const maxQuantity = 10_000

export function validQuantity(value) {
  return /^\d+$/.test(String(value)) && Number(value) >= 1 && Number(value) <= maxQuantity
}

function readCart(key) {
  try {
    const items = JSON.parse(sessionStorage.getItem(key))
    return Array.isArray(items) ? items : null
  } catch {
    return null
  }
}

export function useCart(accountId) {
  const key = accountId ? `${cartKey}.${accountId}` : null
  const [items, setItems] = useState(() => key ? (readCart(key) ?? readCart(cartKey) ?? []) : [])

  useEffect(() => {
    if (!key || readCart(cartKey) === null) return
    try {
      if (readCart(key) === null) sessionStorage.setItem(key, JSON.stringify(items))
      sessionStorage.removeItem(cartKey)
    } catch {
      // A failed write leaves the legacy cart available for another attempt.
    }
  }, [key, items])

  function update(next) {
    if (!key) return
    setItems(next)
    try {
      sessionStorage.setItem(key, JSON.stringify(next))
    } catch {
      // Keep the current page usable if browser storage is unavailable.
    }
  }

  function add(product, quantity) {
    if (!key) return '請先登入客戶帳號。'
    if (!validQuantity(quantity)) return '請輸入 1 到 10,000 的整數。'
    const addedQuantity = Number(quantity)
    const existing = items.find((item) => item.product_id === product.id)
    if (existing) {
      const currentQuantity = validQuantity(existing.quantity) ? Number(existing.quantity) : 0
      const total = currentQuantity + addedQuantity
      if (total > maxQuantity) return '此商品在購物車中的數量不可超過 10,000 件。'
      update(items.map((item) => item === existing ? { ...item, quantity: total } : item))
    } else {
      if (items.length >= maxCartItems) return '購物車已達單筆訂單的品項上限。'
      update([...items, {
        lineId: crypto.randomUUID(),
        product_id: product.id,
        name: product.name,
        expected_unit_price: product.price,
        quantity: addedQuantity,
      }])
    }
    return ''
  }

  return {
    items,
    add,
    remove: (lineId) => update(items.filter((item) => item.lineId !== lineId)),
    setQuantity: (lineId, quantity) => update(items.map((item) => item.lineId === lineId ? { ...item, quantity } : item)),
    updatePrices(changes) {
      const prices = new Map(changes.map((change) => [change.product_id, change.current_unit_price]))
      update(items.map((item) => prices.has(item.product_id)
        ? { ...item, expected_unit_price: prices.get(item.product_id) }
        : item))
    },
    removeOrdered(ordered) {
      const orderedQuantities = new Map(ordered.map((item) => [item.lineId, item.quantity]))
      update(items.flatMap((item) => {
        const orderedQuantity = orderedQuantities.get(item.lineId)
        if (!orderedQuantity) return [item]
        const remaining = Number(item.quantity) - orderedQuantity
        return remaining > 0 ? [{ ...item, quantity: remaining }] : []
      }))
    },
  }
}
