import { useEffect, useState } from 'react'
import { useAccountSession } from '../components/AccountAccess.jsx'
import { LoadState, useResource } from '../components/DataState.jsx'
import { ShopCheckout } from '../components/ShopCheckout.jsx'
import { ShopOrders } from '../components/ShopOrders.jsx'
import { Pagination, usePage } from '../paging.jsx'

const fulfillmentLabels = { procurement: '待採購', in_stock: '現貨' }
const priceFormat = new Intl.NumberFormat('zh-TW', { maximumFractionDigits: 2 })
const maxId = 2147483647

function queryInteger(value) {
  if (!/^\d+$/.test(value ?? '')) return 0
  const number = Number(value)
  return number <= maxId ? number : 0
}

function browsePath({ fulfillment, category, offset }, productId) {
  const query = new URLSearchParams()
  if (fulfillment === 'in_stock') query.set('fulfillment_type', fulfillment)
  if (category) query.set('category_id', category)
  if (offset) query.set('offset', offset)
  const path = productId ? `/shop/products/${productId}` : '/shop'
  return query.size ? `${path}?${query}` : path
}

function ProductPhoto({ productId, imageId, alt, eager = false }) {
  const [failed, setFailed] = useState(false)
  if (!imageId || failed) return <div className="shop-photo-empty">暫無圖片</div>
  return (
    <img
      src={`/api/shop/products/${productId}/images/${imageId}`}
      alt={alt}
      loading={eager ? 'eager' : 'lazy'}
      onError={() => setFailed(true)}
    />
  )
}

function ProductFacts({ product }) {
  return (
    <div className="shop-product-facts">
      <p className="shop-product-price">售價 {priceFormat.format(product.price)}</p>
      <p className="muted">{fulfillmentLabels[product.fulfillment_type]}{product.category && ` · ${product.category.name}`}</p>
      {product.fulfillment_type === 'in_stock' && <p className="muted">現貨庫存 {product.stock} 件</p>}
    </div>
  )
}

function BrowseProducts({ browse }) {
  const categories = useResource('/shop/categories')
  const { category, fulfillment, offset } = browse
  const products = usePage('/shop/products', {
    fulfillment_type: fulfillment,
    category_id: category || '',
  }, offset)
  const categoryChoices = categories.data ?? []

  return (
    <>
      <div className="shop-toolbar">
        <nav aria-label="供貨類型" className="shop-tabs">
          {Object.entries(fulfillmentLabels).map(([type, label]) => (
            <a
              key={type}
              aria-current={fulfillment === type ? 'page' : undefined}
              href={browsePath({ fulfillment: type, category, offset: 0 })}
            >{label}</a>
          ))}
        </nav>
        <label>
          分類
          <select
            value={category}
            disabled={!categories.data}
            onChange={(event) => window.location.assign(browsePath({ fulfillment, category: Number(event.target.value), offset: 0 }))}
          >
            <option value="0">所有分類</option>
            {category > 0 && !categoryChoices.some(({ id }) => id === category) && (
              <option value={category}>目前分類</option>
            )}
            {categoryChoices.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
          </select>
        </label>
      </div>
      <LoadState {...categories} />
      <LoadState {...products} />
      {products.data && (
        <>
          {products.data.items.length === 0 ? <p className="shop-empty">目前沒有符合條件的商品。</p> : (
            <ul className="shop-grid" aria-label={`${fulfillmentLabels[fulfillment]}商品`}>
              {products.data.items.map((product) => (
                <li className="panel shop-card" key={product.id}>
                  <a href={browsePath(browse, product.id)}>
                    <div className="shop-card-photo">
                      <ProductPhoto productId={product.id} imageId={product.cover_image_id} alt="" />
                    </div>
                    <div className="shop-card-body">
                      <h2>{product.name}</h2>
                      <ProductFacts product={product} />
                    </div>
                  </a>
                </li>
              ))}
            </ul>
          )}
          {(products.data.total > products.data.limit || offset > 0) && (
            <Pagination page={products.data} onChange={(next) => window.location.assign(browsePath({ ...browse, offset: next }))} />
          )}
        </>
      )}
    </>
  )
}

function ProductDetail({ productId, browse, access }) {
  const details = useResource(productId ? `/shop/products/${productId}` : null)
  const notFound = !productId || details.status === 404

  return (
    <>
      <a className="shop-back" href={browsePath(browse)}>← 回商品列表</a>
      {notFound ? <h1 className="shop-empty">找不到這個商品</h1> : <LoadState {...details} />}
      {details.data && (
        <article className="shop-detail">
          <div className="shop-gallery" aria-label="商品圖片">
            <div className="shop-cover">
              <ProductPhoto
                productId={productId}
                imageId={details.data.product.cover_image_id}
                alt={`${details.data.product.name}封面`}
                eager
              />
            </div>
            {details.data.image_ids.length > 1 && (
              <ul className="shop-gallery-more">
                {details.data.image_ids.slice(1).map((imageId, index) => (
                  <li key={imageId}>
                    <ProductPhoto productId={productId} imageId={imageId} alt={`${details.data.product.name}圖片 ${index + 2}`} />
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="shop-detail-body">
            <h1>{details.data.product.name}</h1>
            <ProductFacts product={details.data.product} />
            {details.data.product.fulfillment_type === 'procurement' && (
              <ShopCheckout product={details.data.product} canOrder={details.data.can_order} access={access} />
            )}
          </div>
        </article>
      )}
    </>
  )
}

export function ShopPage() {
  const access = useAccountSession()
  useEffect(() => {
    function restore(event) {
      if (event.persisted) window.location.reload()
    }
    window.addEventListener('pageshow', restore)
    return () => window.removeEventListener('pageshow', restore)
  }, [])

  const { pathname, searchParams } = new URL(window.location.href)
  const route = pathname.replace(/\/$/, '')
  const productMatch = route.match(/^\/shop\/products\/(\d+)$/)
  const orderMatch = route.match(/^\/shop\/orders\/(\d+)$/)
  const orderPage = route === '/shop/orders' || route.startsWith('/shop/orders/')
  const browse = {
    fulfillment: searchParams.get('fulfillment_type') === 'in_stock' ? 'in_stock' : 'procurement',
    category: queryInteger(searchParams.get('category_id')),
    offset: queryInteger(searchParams.get('offset')),
  }
  const account = access.session?.account

  return (
    <div className="shop">
      <header className="shop-header">
        <a href="/shop">Daigou-desk</a>
        <nav aria-label="商城導覽" className="shop-nav">
          <a href="/shop/orders" aria-current={orderPage ? 'page' : undefined}>我的訂單</a>
          <a href="/">營運後台</a>
          {account?.role === 'customer' && <button disabled={access.busy} onClick={access.logout}>登出</button>}
        </nav>
      </header>
      <main className="shop-content">
        {account?.role === 'customer' && access.error && <p className="error" role="alert">{access.error}</p>}
        {route === '/shop' && <BrowseProducts browse={browse} />}
        {orderPage && <ShopOrders access={access} orderId={route === '/shop/orders' ? null : queryInteger(orderMatch?.[1])} />}
        {route !== '/shop' && !orderPage && (
          <ProductDetail productId={queryInteger(productMatch?.[1])} browse={browse} access={access} />
        )}
      </main>
    </div>
  )
}
