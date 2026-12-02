import { useState } from 'react'
import { api } from '../api.js'
import { LoadState, useResource } from './DataState.jsx'
import { listingNames, ProductPhoto } from './ProductCard.jsx'

export function ProductPublication({ product, onChanged }) {
  const path = `/products/${product.id}`
  const images = useResource(`${path}/images`)
  const published = product.publication_status === 'published'
  const cover = images.data?.[0]
  const [file, setFile] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function change(operation) {
    setBusy(true)
    setError('')
    try {
      await operation()
    } catch (error) {
      setError(error.message)
    } finally {
      setBusy(false)
    }
  }

  async function upload(event) {
    event.preventDefault()
    const form = event.currentTarget
    await change(async () => {
      await api(`${path}/images`, { method: 'POST', body: file })
      form.reset()
      setFile(null)
      images.retry()
    })
  }

  function remove(image) {
    if (!window.confirm('確定移除這張圖片？')) return
    return change(async () => {
      await api(`${path}/images/${image.id}`, { method: 'DELETE' })
      images.retry()
    })
  }

  function setCover(image) {
    return change(async () => {
      await api(`${path}/images/${image.id}/cover`, { method: 'PATCH' })
      images.retry()
    })
  }

  function togglePublication() {
    return change(async () => {
      const updated = await api(`${path}/publication`, {
        method: 'PATCH',
        body: { publication_status: published ? 'draft' : 'published' },
      })
      onChanged(updated)
    })
  }

  return (
    <section className="panel admin-product-panel" aria-label="預覽圖與上架">
      <div className="admin-product-panel-heading">
        <h2>預覽圖與上架</h2>
        <div className="button-row">
          <span className="product-listing-badge" data-status={product.listing_status}>{listingNames[product.listing_status]}</span>
          <button type="button" onClick={togglePublication} disabled={busy || (!published && !cover)}>
            {published ? '下架' : '上架'}
          </button>
        </div>
      </div>
      <LoadState {...images} />
      {images.data && (
        <div className="admin-product-cover">
          <ProductPhoto src={cover ? `/api${path}/images/${cover.id}` : null} alt={`${product.name}封面`} eager />
        </div>
      )}
      {images.data?.length === 0 && <p className="muted">上傳一張圖片即可上架。</p>}
      {cover && (
        <ul className="product-images" aria-label="商品圖片">
          {images.data.map((image, index) => (
            <li key={image.id}>
              <div className="admin-product-thumbnail">
                <ProductPhoto src={`/api${path}/images/${image.id}`} alt={index === 0 ? '商品封面' : `商品圖片 ${index + 1}`} />
              </div>
              {index === 0 ? <span className="muted">目前封面</span> : (
                <button type="button" className="text-button" aria-label={`將圖片 ${index + 1} 設為封面`}
                  onClick={() => setCover(image)} disabled={busy}>設為封面</button>
              )}
              <button type="button" className="text-button" aria-label={`移除圖片 ${index + 1}`}
                onClick={() => remove(image)} disabled={busy}>移除</button>
            </li>
          ))}
        </ul>
      )}
      <form className="admin-product-upload" onSubmit={upload} aria-busy={busy}>
        <label>
          新增圖片
          <input type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => setFile(event.target.files[0])} disabled={busy} />
          <span className="muted">JPEG、PNG 或 WebP，最多 5 MiB</span>
        </label>
        <div className="button-row">
          <button disabled={!file || busy}>上傳圖片</button>
        </div>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  )
}
