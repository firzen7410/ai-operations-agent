import { useState } from 'react'
import { api } from '../api.js'
import { LoadState, useResource } from './DataState.jsx'

export function ProductPublication({ product, onChanged, onClose }) {
  const path = `/products/${product.id}`
  const images = useResource(`${path}/images`)
  const [published, setPublished] = useState(product.publication_status === 'published')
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

  function togglePublication() {
    return change(async () => {
      const updated = await api(`${path}/publication`, {
        method: 'PATCH',
        body: { publication_status: published ? 'draft' : 'published' },
      })
      setPublished(updated.publication_status === 'published')
      onChanged()
    })
  }

  return (
    <section className="panel editor" aria-label="圖片與上架">
      <div className="page-heading">
        <div><h2>{product.name}的圖片與上架</h2><p>{published ? '已上架' : '草稿'}</p></div>
        <div className="button-row">
          <button type="button" className="primary" onClick={togglePublication} disabled={busy || images.loading}>
            {published ? '下架' : '上架'}
          </button>
          <button type="button" onClick={onClose} disabled={busy}>關閉</button>
        </div>
      </div>
      <LoadState {...images} />
      {images.data?.length > 0 && (
        <ul className="product-images" aria-label="商品圖片">
          {images.data.map((image, index) => (
            <li key={image.id}>
              <img src={`/api${path}/images/${image.id}`} alt={index === 0 ? '商品封面' : `商品圖片 ${index + 1}`} />
              <span>{index === 0 ? '封面' : `圖片 ${index + 1}`}</span>
              <button type="button" onClick={() => remove(image)} disabled={busy}>移除</button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={upload} aria-busy={busy}>
        <label>
          新增圖片（JPEG、PNG 或 WebP，最多 5 MiB）
          <input type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => setFile(event.target.files[0])} disabled={busy} />
        </label>
        <div className="button-row">
          <button disabled={!file || busy}>上傳圖片</button>
        </div>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  )
}
