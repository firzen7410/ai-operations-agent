import { useState } from 'react'
import { api } from '../api.js'
import { LoadState, useResource } from '../components/DataState.jsx'
import { ProductPublication } from '../components/ProductPublication.jsx'
import { Pagination, usePage } from '../paging.jsx'

const emptyFilters = { name: '', sku: '', stock_below: '' }
const fulfillmentLabels = { procurement: '待採購', in_stock: '現貨' }

function ProductEditor({ product, categoryState, onSaved, onCancel }) {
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
      onSaved(saved)
    } catch (error) {
      setError(error.message)
      setBusy(false)
    }
  }

  return (
    <section className="panel editor" aria-label={product ? '編輯商品' : '新增商品'}>
      <h2>{product ? '編輯商品' : '新增商品'}</h2>
      <form onSubmit={submit} aria-busy={busy}>
        <div className="form-grid">
          <label>SKU<input name="sku" maxLength={64} value={form.sku} onChange={change} required /></label>
          <label>商品名稱<input name="name" maxLength={200} value={form.name} onChange={change} required /></label>
          <label>單價<input type="number" name="price" min="0" max="9999999.99" step="0.01" value={form.price} onChange={change} required /></label>
          <label>
            分類
            <select name="category_id" value={form.category_id} onChange={change} disabled={!categoryState.data}>
              <option value="">待分類</option>
              {!categoryState.data && form.category_id && <option value={form.category_id}>目前分類</option>}
              {categoryState.data?.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          <label>
            供貨類型
            <select name="fulfillment_type" value={form.fulfillment_type} onChange={change}>
              {Object.entries(fulfillmentLabels).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </label>
          <label>
            接單狀態
            <select name="accepts_orders" value={form.accepts_orders} onChange={change}>
              <option value="false">停止接單</option>
              <option value="true">開放接單</option>
            </select>
          </label>
          {form.fulfillment_type === 'in_stock' && (
            <label>現貨數量<input type="number" name="stock" min="0" max="2147483647" step="1" value={form.stock} onChange={change} required /></label>
          )}
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="button-row">
          <button className="primary" disabled={busy}>{busy ? '儲存中…' : '儲存商品'}</button>
          <button type="button" onClick={onCancel} disabled={busy}>取消</button>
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
    <section className="panel editor" aria-label="新增分類">
      <h2>新增分類</h2>
      <form onSubmit={submit} aria-busy={busy}>
        <div className="form-grid">
          <label>分類名稱<input maxLength={200} value={name} onChange={(event) => setName(event.target.value)} required /></label>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="button-row">
          <button className="primary" disabled={busy || !name.trim()}>儲存分類</button>
          <button type="button" onClick={onCancel} disabled={busy}>取消</button>
        </div>
      </form>
    </section>
  )
}

export function ProductsPage({ initialSku = '' }) {
  const [inputs, setInputs] = useState(() => ({ ...emptyFilters, sku: initialSku }))
  const [filters, setFilters] = useState(inputs)
  const [offset, setOffset] = useState(0)
  const [version, setVersion] = useState(0)
  const [editor, setEditor] = useState(undefined)
  const [imageProduct, setImageProduct] = useState(null)
  const [addingCategory, setAddingCategory] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const { data, loading, error: loadError } = usePage('/products', filters, offset, version)
  const categories = useResource('/product-categories')
  const categoryNames = new Map(categories.data?.map(({ id, name }) => [id, name]))

  function applyFilters(event) {
    event.preventDefault()
    setOffset(0)
    setFilters({ ...inputs, name: inputs.name.trim(), sku: inputs.sku.trim() })
  }

  function refresh() {
    setEditor(undefined)
    setVersion((current) => current + 1)
  }

  function saveProduct(product) {
    setError('')
    setConfirmation(`已${editor ? '更新' : '新增'}商品 ${product.sku}（ID ${product.id}）。`)
    refresh()
  }

  function saveCategory(category) {
    setAddingCategory(false)
    setConfirmation(`已新增分類「${category.name}」。`)
    categories.retry()
  }

  async function remove(product) {
    if (!window.confirm(`確定刪除「${product.name}」？`)) return
    setDeleting(true)
    setError('')
    setConfirmation('')
    try {
      await api(`/products/${product.id}`, { method: 'DELETE' })
      if (data.items.length === 1 && offset > 0) setOffset(Math.max(0, offset - data.limit))
      refresh()
    } catch (error) {
      setError(error.message)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <>
      <header className="page-heading">
        <div><h1>商品管理</h1><p>維護分類、售價、庫存及接單狀態。</p></div>
        <div className="button-row">
          <button type="button" onClick={() => setAddingCategory(true)} disabled={addingCategory}>新增分類</button>
          <button type="button" className="primary" onClick={() => setEditor(null)} disabled={editor !== undefined}>新增商品</button>
        </div>
      </header>
      <LoadState {...categories} />
      {addingCategory && <CategoryEditor onSaved={saveCategory} onCancel={() => setAddingCategory(false)} />}
      {editor !== undefined && (
        <ProductEditor product={editor} categoryState={categories} onSaved={saveProduct} onCancel={() => setEditor(undefined)} />
      )}
      {imageProduct && (
        <ProductPublication
          key={imageProduct.id}
          product={imageProduct}
          onChanged={() => setVersion((value) => value + 1)}
          onClose={() => setImageProduct(null)}
        />
      )}
      <section className="panel data-panel">
        <form className="filter-form" onSubmit={applyFilters}>
          <label>商品名稱<input value={inputs.name} maxLength={200} onChange={(event) => setInputs({ ...inputs, name: event.target.value })} /></label>
          <label>SKU<input value={inputs.sku} maxLength={64} onChange={(event) => setInputs({ ...inputs, sku: event.target.value })} /></label>
          <label>庫存低於<input type="number" min="0" max="2147483647" value={inputs.stock_below} onChange={(event) => setInputs({ ...inputs, stock_below: event.target.value })} /></label>
          <button className="primary">搜尋</button>
        </form>
        {loading && <p role="status">載入商品中…</p>}
        {confirmation && <p role="status">{confirmation}</p>}
        {(error || loadError) && <p className="error" role="alert">{error || loadError}</p>}
        {data && (
          <>
            <div className="table-wrap">
              <table aria-label="商品列表">
                <thead>
                  <tr><th>商品名稱</th><th>SKU</th><th>分類</th><th>供貨類型</th><th>單價</th><th>庫存</th><th>接單</th><th>上架</th><th>操作</th></tr>
                </thead>
                <tbody>
                  {data.items.map((product) => (
                    <tr key={product.id}>
                      <td>{product.name}</td><td><code>{product.sku}</code></td>
                      <td>{product.category_id === null ? '待分類' : (categoryNames.get(product.category_id) ?? '—')}</td>
                      <td>{fulfillmentLabels[product.fulfillment_type]}</td>
                      <td>{product.price}</td><td>{product.stock}</td>
                      <td>{product.accepts_orders ? '開放接單' : '停止接單'}</td>
                      <td>{product.publication_status === 'published' ? '已上架' : '草稿'}</td>
                      <td className="row-actions">
                        <button type="button" className="text-button" disabled={imageProduct !== null || deleting} onClick={() => setImageProduct(product)}>圖片與上架</button>
                        <button type="button" className="text-button" disabled={deleting || editor !== undefined} onClick={() => setEditor(product)}>編輯</button>
                        <button type="button" className="text-button danger" disabled={deleting || editor !== undefined || imageProduct?.id === product.id} onClick={() => remove(product)}>刪除</button>
                      </td>
                    </tr>
                  ))}
                  {data.items.length === 0 && <tr><td colSpan="9">沒有符合條件的商品。</td></tr>}
                </tbody>
              </table>
            </div>
            <Pagination page={data} onChange={setOffset} />
          </>
        )}
      </section>
    </>
  )
}
