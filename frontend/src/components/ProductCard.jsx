import { useState } from 'react'
import '../product-cards.css'

export const fulfillmentNames = { procurement: '代購', in_stock: '現貨' }
export const listingNames = { published: '已上架', unpublished: '未上架', draft: '草稿' }
export const priceFormat = new Intl.NumberFormat('zh-TW', { maximumFractionDigits: 2 })

export function ProductPhoto({ src, alt, eager = false }) {
  const [failedSource, setFailedSource] = useState(null)
  if (!src || failedSource === src) return <div className="product-photo-empty">暫無圖片</div>
  return <img src={src} alt={alt} loading={eager ? 'eager' : 'lazy'} onError={() => setFailedSource(src)} />
}

export function ProductCard({ product, href, imageSrc, metadata, showListing = false }) {
  return (
    <li className="product-card">
      <a href={href}>
        <div className="product-card-photo">
          <ProductPhoto src={imageSrc} alt="" />
          {showListing && (
            <span className="product-listing-badge" data-status={product.listing_status}>
              {listingNames[product.listing_status]}
            </span>
          )}
        </div>
        <div className="product-card-body">
          <div className="product-card-labels">
            <span className="product-fulfillment" data-type={product.fulfillment_type}>
              {fulfillmentNames[product.fulfillment_type]}
            </span>
            {metadata && <span className="product-card-metadata">{metadata}</span>}
          </div>
          <h3>{product.name}</h3>
          <p className="product-price">$ {priceFormat.format(product.price)}</p>
        </div>
      </a>
    </li>
  )
}
