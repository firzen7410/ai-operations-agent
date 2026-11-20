import { useState } from 'react'
import { api, formatTime } from '../api.js'
import { Pagination, usePage } from '../paging.jsx'
import { LoadState } from './DataState.jsx'

const statusLabels = { open: '待處理', acknowledged: '已確認', resolved: '已結案' }
export const anomalyLabels = {
  sales_spike: '銷量異常增加', sales_drop: '銷量異常下降',
  low_stock: '低庫存', stockout_risk: '缺貨風險',
}
const metrics = {
  recent_units: ['近七天', ' 件'], previous_units: ['前七天', ' 件'], change_pct: ['銷量變化', '%'],
  stock: ['目前庫存', ' 件'], cover_days: ['庫存可支撐', ' 天'],
}

export function Anomalies({ onNavigate, onReview }) {
  const [status, setStatus] = useState('open')
  const [offset, setOffset] = useState(0)
  const [version, setVersion] = useState(0)
  const [saving, setSaving] = useState(null)
  const [reviewError, setReviewError] = useState('')
  const resource = usePage('/anomalies', { status }, offset, version)
  const retry = () => setVersion((value) => value + 1)

  async function review(event) {
    setSaving(event.id)
    setReviewError('')
    try {
      await api('/anomalies/' + event.id, {
        method: 'PATCH', body: { status: event.status === 'open' ? 'acknowledged' : 'open' },
      })
      if (resource.data?.items.length === 1 && offset > 0) {
        setOffset(Math.max(0, offset - resource.data.limit))
      }
      retry()
      onReview()
    } catch (error) {
      setReviewError(error.message)
    } finally {
      setSaving(null)
    }
  }

  return (
    <section className="panel" aria-labelledby="anomalies-heading">
      <div className="panel-heading">
        <h2 id="anomalies-heading">營運異常</h2>
        <label>處理狀態<select value={status} onChange={(event) => {
          setStatus(event.target.value); setOffset(0); setReviewError('')
        }}>
          {Object.entries(statusLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          <option value="">全部</option>
        </select></label>
      </div>
      <LoadState {...resource} retry={retry} />
      {reviewError && <p className="error" role="alert">{reviewError}</p>}
      {resource.data && <>
        {!resource.data.items.length && <p className="dashboard-notice">目前沒有符合條件的異常紀錄。</p>}
        {resource.data.items.map((event) => (
          <article className="anomaly-card" key={event.id}>
            <div className="panel-heading">
              <div>
                <h3>{anomalyLabels[event.kind]} · {event.product_id
                  ? <a href={'/products?sku=' + encodeURIComponent(event.sku)} onClick={onNavigate}>{event.product_name}</a>
                  : event.product_name}</h3>
                <p>#{event.id} · {formatTime(event.detected_at)} · {statusLabels[event.status]}</p>
              </div>
              <span className={event.severity === 'high' ? 'status failed' : 'status pending'}>
                {event.severity === 'high' ? '高' : '中'}嚴重度
              </span>
            </div>
            <ul className="inline-metrics">
              {Object.entries(event.evidence).filter(([key]) => metrics[key]).map(([key, value]) => (
                <li key={key}>{metrics[key][0]} <strong>{value === null ? '無法比較' : value + metrics[key][1]}</strong></li>
              ))}
            </ul>
            <p>{event.rule}</p>
            {event.ai_summary && <p className="narrative">{event.ai_summary}</p>}
            {!event.ai_summary && <p className="muted">{event.ai_status === 'failed' ? 'AI 解釋生成失敗' : '等待 AI 解釋'}</p>}
            {event.status !== 'resolved' && <button type="button" disabled={saving !== null} onClick={() => review(event)}>
              {event.status === 'open' ? '標為已確認' : '移回待處理'}
            </button>}
          </article>
        ))}
        {resource.data.total > resource.data.limit && <Pagination page={resource.data} onChange={setOffset} />}
      </>}
    </section>
  )
}
