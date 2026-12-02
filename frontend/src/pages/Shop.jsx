import { useEffect } from 'react'
import heroImage from '../assets/storefront-hero.webp'
import { useCart } from '../cart.js'
import { AuthScreen, CustomerAccountPrompt, customerLoginUrl } from '../components/AccountAccess.jsx'
import { LoadState, useResource } from '../components/DataState.jsx'
import { fulfillmentNames, priceFormat, ProductCard, ProductPhoto } from '../components/ProductCard.jsx'
import { AddToCart, ShopCart } from '../components/ShopCart.jsx'
import { pendingProductCheckout, ShopCheckout } from '../components/ShopCheckout.jsx'
import { ShopOrders } from '../components/ShopOrders.jsx'
import { useNavigation } from '../navigation.jsx'
import { Pagination } from '../paging.jsx'
import '../storefront.css'

const fulfillmentLabels = { all: '全部商品', ...fulfillmentNames }
const maxId = 2147483647
const pageSize = 12

function queryInteger(value) {
  if (!/^\d+$/.test(value ?? '')) return 0
  const number = Number(value)
  return number <= maxId ? number : 0
}

function browsePath({ fulfillment, category, offset }, productId) {
  const query = new URLSearchParams()
  if (fulfillment !== 'all') query.set('fulfillment_type', fulfillment)
  if (category) query.set('category_id', category)
  if (offset) query.set('offset', offset)
  const path = productId ? `/shop/products/${productId}` : '/'
  return query.size ? `${path}?${query}` : path
}

function catalogPath(browse) {
  return `${browsePath(browse)}#catalog`
}

function shopImage(productId, imageId) {
  return imageId ? `/api/shop/products/${productId}/images/${imageId}` : null
}

function ProductFacts({ product }) {
  return (
    <div className="shop-product-facts">
      <p className="product-price">$ {priceFormat.format(product.price)}</p>
      <p className="muted">{fulfillmentLabels[product.fulfillment_type]}{product.category && ` · ${product.category.name}`}</p>
      {product.fulfillment_type === 'in_stock' && <p className="muted">現貨庫存 {product.stock} 件</p>}
    </div>
  )
}

function StorefrontHero() {
  return (
    <section className="shop-hero" aria-labelledby="shop-title">
      <div className="shop-hero-copy">
        <h1 id="shop-title">代購與現貨選物</h1>
        <p>逛逛現貨，或選購開放接單的代購商品。</p>
        <div className="shop-hero-actions">
          <a href="/#catalog" className="shop-hero-action">瀏覽全部商品</a>
          <a href="/?fulfillment_type=in_stock#catalog" className="shop-hero-action shop-hero-secondary">瀏覽現貨</a>
        </div>
      </div>
      <div className="shop-hero-media">
        <img className="shop-hero-image" src={heroImage} alt="" fetchPriority="high" />
      </div>
    </section>
  )
}

function BrowseProducts({ browse }) {
  const { navigate } = useNavigation()
  const categories = useResource('/shop/categories')
  const { category, fulfillment, offset } = browse
  const query = new URLSearchParams({ fulfillment_type: fulfillment, offset, limit: pageSize })
  if (category) query.set('category_id', category)
  const products = useResource(`/shop/products?${query}`)
  const categoryChoices = categories.data ?? []
  const unfiltered = fulfillment === 'all' && !category && !offset

  return (
    <section className="shop-catalog" id="catalog" aria-labelledby="catalog-title" tabIndex={-1}>
      <h2 id="catalog-title">商品一覽</h2>
      <div className="shop-toolbar">
        <nav aria-label="供貨類型" className="shop-tabs">
          {Object.entries(fulfillmentLabels).map(([type, label]) => (
            <a
              key={type}
              aria-current={fulfillment === type ? 'page' : undefined}
              href={catalogPath({ fulfillment: type, category, offset: 0 })}
            >{label}</a>
          ))}
        </nav>
        <label>
          分類
          <select
            value={category}
            disabled={!categories.data}
            onChange={(event) => navigate(catalogPath({ fulfillment, category: Number(event.target.value), offset: 0 }))}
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
          {products.data.items.length === 0 ? (
            <div className="shop-empty">
              <p>{unfiltered ? '目前尚未上架商品。' : '目前沒有符合條件的商品。'}</p>
              {!unfiltered && <a className="action-link" href="/#catalog">瀏覽全部商品</a>}
            </div>
          ) : (
            <ul className="product-grid" aria-label="商品列表">
              {products.data.items.map((product) => (
                <ProductCard key={product.id} product={product} href={browsePath(browse, product.id)}
                  imageSrc={shopImage(product.id, product.cover_image_id)} metadata={product.category?.name} />
              ))}
            </ul>
          )}
          {(products.data.total > products.data.limit || offset > 0) && (
            <Pagination page={products.data} onChange={(next) => navigate(catalogPath({ ...browse, offset: next }))} />
          )}
        </>
      )}
    </section>
  )
}

function ProductDetail({ productId, browse, access, cart, cartAccountId }) {
  const details = useResource(productId ? `/shop/products/${productId}` : null)
  const notFound = !productId || details.status === 404
  const pending = cartAccountId && pendingProductCheckout(cartAccountId, productId)

  return (
    <>
      <a className="action-link shop-back" href={catalogPath(browse)}>回商品列表</a>
      {notFound ? <h1 className="shop-empty">找不到這個商品</h1> : <LoadState {...details} />}
      {details.data && (
        <article className="shop-detail">
          <div className="shop-gallery" aria-label="商品圖片">
            <div className="shop-cover">
              <ProductPhoto
                src={shopImage(productId, details.data.product.cover_image_id)}
                alt={`${details.data.product.name}封面`}
                eager
              />
            </div>
            {details.data.image_ids.length > 1 && (
              <ul className="shop-gallery-more">
                {details.data.image_ids.slice(1).map((imageId, index) => (
                  <li key={imageId}>
                    <ProductPhoto src={shopImage(productId, imageId)} alt={`${details.data.product.name}圖片 ${index + 2}`} />
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="shop-detail-body">
            <h1>{details.data.product.name}</h1>
            <ProductFacts product={details.data.product} />
            {pending ? (
              <ShopCheckout product={details.data.product} canOrder={details.data.can_order} access={access} />
            ) : <AddToCart product={details.data.product} canOrder={details.data.can_order} cart={cart} accountId={cartAccountId} />}
          </div>
        </article>
      )}
    </>
  )
}

function CartLink({ count, current }) {
  return (
    <a className="shop-cart-link" href="/shop/cart" aria-current={current ? 'page' : undefined}
      aria-label={count ? `購物車（${count} 個品項）` : '購物車'}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M2 3h3l2.6 11.2a2 2 0 0 0 1.9 1.5h8.9a2 2 0 0 0 1.9-1.5L22 7H6" />
        <circle cx="10" cy="20" r="1.2" />
        <circle cx="18" cy="20" r="1.2" />
      </svg>
      {count > 0 && <span className="cart-count" aria-hidden="true">{count}</span>}
    </a>
  )
}

function CustomerLoginPage({ access, signedIn }) {
  const { location, navigate } = useNavigation()
  useEffect(() => {
    if (!signedIn) return
    const requested = location.searchParams.get('returnTo') ?? '/'
    const allowed = /^\/shop\/(?:products\/\d+|orders(?:\/\d+)?|cart)(?:\?[^#]*)?$/.test(requested)
    navigate(allowed ? requested : '/', { replace: true })
  }, [location, navigate, signedIn])

  return (
    <AuthScreen title="客戶登入或註冊" busy={access.busy}>
      {signedIn ? <p role="status">正在返回商城…</p> : <CustomerAccountPrompt access={access} />}
    </AuthScreen>
  )
}

export function ShopPage({ route, access }) {
  const account = access.session?.account
  const cartAccountId = account?.role === 'customer' && access.session.customer_registered ? account.id : null
  return <ShopContent key={cartAccountId ?? 'guest'} route={route} access={access} cartAccountId={cartAccountId} />
}

function ShopContent({ route, access, cartAccountId }) {
  const cart = useCart(cartAccountId)
  const { location } = useNavigation()
  const { searchParams } = location
  const home = route === '/' || route === '/shop'
  const productMatch = route.match(/^\/shop\/products\/(\d+)$/)
  const orderMatch = route.match(/^\/shop\/orders\/(\d+)$/)
  const orderPage = route === '/shop/orders' || route.startsWith('/shop/orders/')
  const cartPage = route === '/shop/cart'
  const fulfillment = searchParams.get('fulfillment_type')
  const browse = {
    fulfillment: fulfillment === 'in_stock' || fulfillment === 'procurement' ? fulfillment : 'all',
    category: queryInteger(searchParams.get('category_id')),
    offset: queryInteger(searchParams.get('offset')),
  }
  const account = access.session?.account
  if (route === '/shop/login') return <CustomerLoginPage access={access} signedIn={Boolean(cartAccountId)} />

  return (
    <div className="shop">
      <header className="app-header shop-header">
        <a className="wordmark" href="/">Daigou Desk</a>
        <nav aria-label="商城導覽" className="app-nav shop-nav">
          <a href="/" aria-current={home ? 'page' : productMatch ? 'location' : undefined}>商品</a>
          <a href="/shop/orders" aria-current={orderPage ? 'page' : undefined}>我的訂單</a>
          {cartAccountId && <CartLink count={cart.items.length} current={cartPage} />}
          {!account && access.session && <a className="app-nav-cta" href={customerLoginUrl()}>登入／註冊</a>}
          {account && <button disabled={access.busy} onClick={access.logout}>登出</button>}
        </nav>
      </header>
      <main className="shop-content">
        {!orderPage && account && access.error && <p className="error" role="alert">{access.error}</p>}
        {home && <><StorefrontHero /><BrowseProducts browse={browse} /></>}
        {orderPage && <ShopOrders access={access} orderId={route === '/shop/orders' ? null : queryInteger(orderMatch?.[1])} />}
        {cartPage && <ShopCart access={access} cart={cart} />}
        {productMatch && (
          <ProductDetail key={productMatch[1]} productId={queryInteger(productMatch[1])} browse={browse} access={access}
            cart={cart} cartAccountId={cartAccountId} />
        )}
        {!home && !orderPage && !productMatch && !cartPage && (
          <div className="shop-empty">
            <h1>找不到這個頁面</h1>
            <a className="action-link" href="/">返回商城</a>
          </div>
        )}
      </main>
    </div>
  )
}
