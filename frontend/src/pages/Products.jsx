import { useState } from 'react'
import { api } from '../api.js'
import { LoadState, useResource } from '../components/DataState.jsx'
import { fulfillmentNames, listingNames, ProductCard } from '../components/ProductCard.jsx'
import { ProductPublication } from '../components/ProductPublication.jsx'
import { useNavigation } from '../navigation.jsx'
import { Pagination } from '../paging.jsx'
import '../product-management.css'

const pageSize = 12
const filterFields = ['name', 'sku', 'min_price', 'max_price', 'fulfillment_type', 'accepts_orders']
const statusTabs = { ...listingNames, all: '全部商品' }

function catalogFilters(search) {
  const filters = Object.fromEntries(filterFields.map((key) => [key, search.get(key) ?? '']))
  const listingStatus = search.get('listing_status')
  filters.listing_status = Object.hasOwn(statusTabs, listingStatus) ? listingStatus : filters.sku ? 'all' : 'published'
  const offset = search.get('offset')
  return { filters, offset: /^\d+$/.test(offset ?? '') && Number(offset) <= 2147483647 ? Number(offset) : 0 }
}

function queryParams(filters, offset) {
  const query = new URLSearchParams(Object.entries(filters).filter(([, value]) => value !== ''))
  if (offset > 0) query.set('offset', offset)
  return query
}

function catalogHref(filters, offset = 0, path = '/seller') {
  const query = queryParams(filters, offset)
  return query.size ? `${path}?${query}` : path
}

function ProductEditor({ product, categoryState, onSaved, onDelete, deleting }) {
  const initialStock = String(product?.stock ?? 0)
  const [form, setForm] = useState({
    sku: product?.sku ?? '',
    name: product?.name ?? '',
    price: product?.price ?? '',
    stock: initialStock,
    category_id: String(product?.category_id ?? ''),
    fulfillment_type: product?.fulfillment_type ?? 'procurement',
    accepts_orders: String(product?.accepts_orders ?? false),
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  function change(event) {
    const { name, value } = event.target
    setForm((current) => ({ ...current, [name]: value }))
  }

  async function submit(event) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      const { stock, category_id, accepts_orders, ...fields } = form
      const body = {
        ...fields,
        category_id: category_id === '' ? null : Number(category_id),
        accepts_orders: accepts_orders === 'true',
      }
      if (fields.fulfillment_type === 'in_stock' && (!product || stock !== initialStock)) {
        body.stock = Number(stock)
      }
      const saved = await api(product ? `/products/${product.id}` : '/products', {
        method: product ? 'PATCH' : 'POST',
        body,
      })
      setForm((current) => ({ ...current, name: saved.name, sku: saved.sku, price: saved.price }))
      onSaved(saved)
    } catch (error) {
      setError(error.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel admin-product-panel" aria-labelledby="product-form-title">
      <h2 id="product-form-title">商品資料</h2>
      <LoadState {...categoryState} />
      <form className="admin-product-form" onSubmit={submit} aria-busy={busy}>
        <fieldset className="admin-product-fields" disabled={busy || deleting} aria-label="商品基本設定">
          <label className="admin-field-wide">商品名稱
            <input name="name" maxLength={200} value={form.name} onChange={change} required />
          </label>
          <label>售價
            <input type="number" name="price" min="0" max="9999999.99" step="0.01" value={form.price} onChange={change} required />
          </label>
          <label>SKU<input name="sku" maxLength={64} value={form.sku} onChange={change} required /></label>
          <label>分類
            <select name="category_id" value={form.category_id} onChange={change} disabled={!categoryState.data}>
              <option value="">待分類</option>
              {!categoryState.data && form.category_id && <option value={form.category_id}>目前分類</option>}
              {categoryState.data?.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          <label>供貨類型
            <select name="fulfillment_type" value={form.fulfillment_type} onChange={change}>
              {Object.entries(fulfillmentNames).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </label>
          <label>接單狀態
            <select name="accepts_orders" value={form.accepts_orders} onChange={change}>
              <option value="false">停止接單</option>
              <option value="true">開放接單</option>
            </select>
          </label>
          {form.fulfillment_type === 'in_stock' && (
            <label>現貨數量
              <input type="number" name="stock" min="0" max="2147483647" step="1" value={form.stock} onChange={change} required />
            </label>
          )}
        </fieldset>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="admin-product-form-actions">
          <button className="primary" disabled={busy || deleting}>
            {busy ? '儲存中…' : product ? '儲存變更' : '建立草稿'}
          </button>
          {product && <button type="button" className="text-button danger" disabled={busy || deleting}
            onClick={onDelete}>{deleting ? '刪除中…' : '刪除商品'}</button>}
        </div>
      </form>
    </section>
  )
}

function CategoryEditor({ onSaved, onCancel }) {
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const category = await api('/product-categories', { method: 'POST', body: { name: name.trim() } })
      onSaved(category)
    } catch (error) {
      setError(error.message)
      setBusy(false)
    }
  }

  return (
    <section className="panel admin-product-panel" aria-label="新增分類">
      <h2>新增分類</h2>
      <form className="admin-category-form" onSubmit={submit} aria-busy={busy}>
        <label>分類名稱
          <input maxLength={200} value={name} onChange={(event) => setName(event.target.value)} required />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="button-row">
          <button className="primary" disabled={busy || !name.trim()}>儲存分類</button>
          <button type="button" onClick={onCancel} disabled={busy}>取消</button>
        </div>
      </form>
    </section>
  )
}

function ProductFilters({ filters }) {
  const { navigate } = useNavigation()
  const [inputs, setInputs] = useState(filters)
  const [error, setError] = useState('')

  function change(event) {
    const { name, value } = event.target
    setInputs((current) => ({ ...current, [name]: value }))
    setError('')
  }

  function submit(event) {
    event.preventDefault()
    if (inputs.min_price && inputs.max_price && Number(inputs.min_price) > Number(inputs.max_price)) {
      setError('最低售價必須小於或等於最高售價。')
      return
    }
    navigate(catalogHref({ ...inputs, name: inputs.name.trim() }))
  }

  return (
    <section className="panel admin-filter-panel" aria-label="商品篩選">
      <nav className="admin-product-tabs" aria-label="商品上架狀態">
        {Object.entries(statusTabs).map(([status, name]) => (
          <a key={status} href={catalogHref({ ...filters, listing_status: status })}
            aria-current={status === filters.listing_status ? 'page' : undefined}>{name}</a>
        ))}
      </nav>
      <form className="admin-product-filters" onSubmit={submit}>
        <label className="admin-name-filter">商品名稱
          <input name="name" type="search" value={inputs.name} maxLength={200} placeholder="搜尋商品名稱" onChange={change} />
        </label>
        <fieldset className="admin-price-filter">
          <legend>售價區間</legend>
          <div>
            <input name="min_price" type="number" min="0" max="9999999.99" step="0.01"
              aria-label="最低售價" placeholder="最低" value={inputs.min_price} onChange={change} />
            <span aria-hidden="true">至</span>
            <input name="max_price" type="number" min="0" max="9999999.99" step="0.01"
              aria-label="最高售價" placeholder="最高" value={inputs.max_price} onChange={change} />
          </div>
        </fieldset>
        <label>供貨類型
          <select name="fulfillment_type" value={inputs.fulfillment_type} onChange={change}>
            <option value="">全部類型</option>
            {Object.entries(fulfillmentNames).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label>接單狀態
          <select name="accepts_orders" value={inputs.accepts_orders} onChange={change}>
            <option value="">全部狀態</option>
            <option value="true">開放接單</option>
            <option value="false">停止接單</option>
          </select>
        </label>
        <div className="button-row admin-filter-actions">
          <button className="primary">搜尋</button>
          <a className="action-link" href={catalogHref({ listing_status: filters.listing_status })}>清除篩選</a>
        </div>
      </form>
      {filters.sku && <p className="muted admin-filter-note">SKU {filters.sku}</p>}
      {error && <p className="error admin-filter-note" role="alert">{error}</p>}
    </section>
  )
}

export function ProductsPage() {
  const { location, navigate } = useNavigation()
  const { filters, offset } = catalogFilters(location.searchParams)
  const [addingCategory, setAddingCategory] = useState(false)
  const [notice, setNotice] = useState('')
  const query = queryParams(filters, offset)
  if (filters.listing_status === 'all') query.delete('listing_status')
  query.set('limit', pageSize)
  const products = useResource(`/products?${query}`)
  const data = products.data

  return (
    <div className="admin-products">
      <header className="page-heading admin-product-heading">
        <h1>商品管理</h1>
        <div className="button-row">
          <button type="button" onClick={() => setAddingCategory(true)} disabled={addingCategory}>新增分類</button>
          <a className="primary admin-product-link" href={catalogHref(filters, offset, '/seller/products/new')}>新增商品</a>
        </div>
      </header>
      {addingCategory && <CategoryEditor onCancel={() => setAddingCategory(false)} onSaved={(category) => {
        setAddingCategory(false)
        setNotice(`已新增分類「${category.name}」。`)
      }} />}
      <ProductFilters key={JSON.stringify(filters)} filters={filters} />
      {notice && <p role="status">{notice}</p>}
      <LoadState {...products} />
      {data && (data.items.length ? (
        <>
          <p className="muted">共 {data.total.toLocaleString('zh-TW')} 件商品</p>
          <ul className="product-grid" aria-label="管理商品列表">
            {data.items.map((product) => (
              <ProductCard key={product.id} product={product} showListing
                href={catalogHref(filters, offset, `/seller/products/${product.id}`)}
                imageSrc={product.cover_image_id ? `/api/products/${product.id}/images/${product.cover_image_id}` : null}
                metadata={product.accepts_orders ? '開放接單' : '停止接單'} />
            ))}
          </ul>
        </>
      ) : <p className="panel admin-product-empty">目前沒有符合條件的商品。</p>)}
      {data && (data.total > data.limit || offset > 0) && (
        <Pagination page={data} showTotal={false} onChange={(next) => navigate(catalogHref(filters, next))} />
      )}
    </div>
  )
}

export function ProductManagementDetail({ productId }) {
  const { location, navigate } = useNavigation()
  const { filters, offset } = catalogFilters(location.searchParams)
  const productResource = useResource(productId ? `/products/${productId}` : null)
  const categories = useResource('/product-categories')
  const [saved, setSaved] = useState(null)
  const [notice, setNotice] = useState('')
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState('')
  const product = saved ?? productResource.data

  function saveProduct(updated) {
    if (!productId) {
      navigate(catalogHref({ listing_status: 'draft' }, 0, `/seller/products/${updated.id}`), { replace: true })
      return
    }
    setSaved(updated)
    setNotice('商品資料已儲存。')
  }

  async function deleteProduct() {
    if (!window.confirm(`確定刪除「${product.name}」？`)) return
    setDeleting(true)
    setError('')
    try {
      await api(`/products/${product.id}`, { method: 'DELETE' })
      navigate(catalogHref(filters))
    } catch (error) {
      setError(error.message)
      setDeleting(false)
    }
  }

  return (
    <div className="admin-products">
      <header className="page-heading admin-product-detail-heading">
        <a className="action-link" href={catalogHref(filters, offset)}>返回商品列表</a>
        <h1>{product?.name ?? (productId ? '商品資料' : '新增商品')}</h1>
      </header>
      <LoadState {...productResource} />
      {notice && <p role="status">{notice}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {(!productId || product) && (
        <div className={product ? 'admin-product-detail-grid' : 'admin-product-create'}>
          <ProductEditor product={product} categoryState={categories} onSaved={saveProduct}
            onDelete={deleteProduct} deleting={deleting} />
          {product && <ProductPublication product={product} onChanged={(updated) => {
            setSaved(updated)
            setNotice(`商品已更新為「${listingNames[updated.listing_status]}」。`)
          }} />}
        </div>
      )}
    </div>
  )
}
