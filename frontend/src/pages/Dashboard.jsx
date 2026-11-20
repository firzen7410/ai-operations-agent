import { useState } from 'react'
import { formatTime } from '../api.js'
import { Anomalies } from '../components/Anomalies.jsx'
import { LoadState, useResource } from '../components/DataState.jsx'
import { SalesTrendChart } from '../components/SalesTrendChart.jsx'
import { offsetDay } from '../dates.js'
import { Pagination, usePage } from '../paging.jsx'

const periods = { hour: '每小時', day: '每日', month: '每月', year: '每年' }
const stockBands = { zero: '0 件', low: '1–9 件', medium: '10–19 件', high: '20 件以上' }
const taipeiDate = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Taipei', year: 'numeric', month: '2-digit', day: '2-digit',
})
const chartDates = {
  hour: new Intl.DateTimeFormat('zh-TW', {
    timeZone: 'Asia/Taipei', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit',
    hourCycle: 'h23',
  }),
  day: new Intl.DateTimeFormat('zh-TW', { timeZone: 'Asia/Taipei', month: 'numeric', day: 'numeric' }),
  month: new Intl.DateTimeFormat('zh-TW', { timeZone: 'Asia/Taipei', year: 'numeric', month: 'numeric' }),
  year: new Intl.DateTimeFormat('zh-TW', { timeZone: 'Asia/Taipei', year: 'numeric' }),
}
const fullDay = new Intl.DateTimeFormat('zh-TW', {
  timeZone: 'Asia/Taipei', year: 'numeric', month: '2-digit', day: '2-digit',
})
const number = new Intl.NumberFormat('zh-TW')
const money = new Intl.NumberFormat('zh-TW', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

function defaultRange() {
  const parts = Object.fromEntries(taipeiDate.formatToParts().map(({ type, value }) => [type, value]))
  const end = [parts.year, parts.month, parts.day].join('-')
  return { start: offsetDay(end, -13), end, granularity: 'day' }
}

function ProductTable({ rows, onNavigate, extra, empty }) {
  if (!rows.length) return <p className="dashboard-notice">{empty}</p>
  return (
    <div className="table-wrap">
      <table className="dashboard-table">
        <thead><tr>
          <th scope="col">商品</th><th scope="col" className="numeric">庫存</th>
          {extra && <><th scope="col" className="numeric">銷量</th><th scope="col" className="numeric">營收</th></>}
        </tr></thead>
        <tbody>{rows.map((product) => (
          <tr key={product.product_id ?? product.id}>
            <td>
              <a href={'/products?sku=' + encodeURIComponent(product.sku)} onClick={onNavigate}>{product.name}</a>
              <small>{product.sku}</small>
            </td>
            <td className="numeric">{number.format(product.stock)}</td>
            {extra && <><td className="numeric">{number.format(product.units_sold)}</td>
              <td className="numeric">{money.format(product.revenue)}</td></>}
          </tr>
        ))}</tbody>
      </table>
    </div>
  )
}

function Kpis({ summary }) {
  const { data } = summary
  if (!data) return <div className="panel"><LoadState {...summary} /></div>

  const entries = [
    ['今日營收', money.format(data.today_revenue)],
    ['今日銷售件數', number.format(data.today_units_sold), number.format(data.today_orders) + ' 筆完成訂單'],
    ['商品總庫存', number.format(data.total_stock)],
    ['SKU 數量', number.format(data.sku_count)],
    ['低庫存商品', number.format(data.low_stock_count), '少於 ' + data.low_stock_below + ' 件'],
    ['未處理異常', number.format(data.unhandled_anomaly_count)],
  ]
  return (
    <dl className="dashboard-kpis" aria-label="營運指標">
      {entries.map(([label, value, help]) => (
        <div className="panel kpi" key={label}>
          <dt>{label}</dt><dd>{value}</dd>{help && <small>{help}</small>}
        </div>
      ))}
    </dl>
  )
}

function InventoryDistribution({ inventory }) {
  const { data } = inventory
  const total = data?.distribution.reduce((sum, band) => sum + band.sku_count, 0)
  return (
    <section className="panel">
      <div className="panel-heading"><h2>庫存分布</h2></div>
      <LoadState {...inventory} />
      {total === 0 && <p className="dashboard-notice">目前沒有商品。</p>}
      {total > 0 && <ul className="stock-bands">{data.distribution.map((band) => (
        <li key={band.band}>
          <span>{stockBands[band.band]}</span>
          <div className="stock-band-track" aria-hidden="true">
            <div style={{ width: band.sku_count * 100 / total + '%' }} />
          </div>
          <strong>{band.sku_count} 個</strong>
        </li>
      ))}</ul>}
    </section>
  )
}

function InventoryDetails({ onNavigate }) {
  const [offset, setOffset] = useState(0)
  const [version, setVersion] = useState(0)
  const resource = usePage('/products', {}, offset, version)
  const page = resource.data
  return (
    <section className="panel">
      <div className="panel-heading"><h2>商品庫存明細</h2></div>
      <LoadState {...resource} retry={() => setVersion((value) => value + 1)} />
      {page && <div className="inventory-pagination">
        <ProductTable rows={page.items} onNavigate={onNavigate} empty="目前沒有商品。" />
        <Pagination page={page} onChange={setOffset} />
      </div>}
    </section>
  )
}

function SalesTrend({ trend, metric, setMetric }) {
  const { data } = trend
  const title = metric === 'revenue' ? '營業額' : '銷售件數'
  const formatValue = (value) => metric === 'revenue' ? money.format(value) : number.format(value) + ' 件'
  const formatBucket = (value) => chartDates[data.granularity].format(new Date(value))
  const hasSales = data?.units_sold > 0

  return (
    <section className="panel sales-trend">
      <div className="panel-heading">
        <div><h2>銷售趨勢</h2>
          {data && <p>{number.format(data.units_sold)} 件 · 營收 {money.format(data.revenue)}</p>}
        </div>
        <div className="chart-metrics" aria-label="趨勢指標">
          <button type="button" aria-pressed={metric === 'units_sold'}
            onClick={() => setMetric('units_sold')}>銷售件數</button>
          <button type="button" aria-pressed={metric === 'revenue'}
            onClick={() => setMetric('revenue')}>營業額</button>
        </div>
      </div>
      <LoadState {...trend} />
      {data && <>
        {hasSales
          ? <SalesTrendChart buckets={data.buckets} title={title} metric={metric}
              dateLabel={formatBucket} valueLabel={formatValue} />
          : <p className="dashboard-notice">這個區間沒有已完成的銷售。</p>}
        <details className="trend-data">
          <summary>查看趨勢資料表</summary>
          <div className="table-wrap">
            <table className="dashboard-table">
              <thead><tr><th scope="col">時間（台灣）</th><th scope="col" className="numeric">銷售件數</th>
                <th scope="col" className="numeric">營業額</th></tr></thead>
              <tbody>{data.buckets.map((bucket) => (
                <tr key={bucket.bucket_start}>
                  <td><time dateTime={bucket.bucket_start}>{data.granularity === 'day'
                    ? fullDay.format(new Date(bucket.bucket_start)) : formatBucket(bucket.bucket_start)}</time></td>
                  <td className="numeric">{number.format(bucket.units_sold)}</td>
                  <td className="numeric">{money.format(bucket.revenue)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </details>
      </>}
    </section>
  )
}

export function DashboardPage({ onNavigate }) {
  const [filters, setFilters] = useState(defaultRange)
  const [draft, setDraft] = useState(filters)
  const [metric, setMetric] = useState('units_sold')
  const [rangeError, setRangeError] = useState('')
  const interval = new URLSearchParams({
    start: filters.start + 'T00:00:00+08:00',
    end: offsetDay(filters.end, 1) + 'T00:00:00+08:00',
  })
  const summary = useResource('/dashboard/summary')
  const trend = useResource('/analytics/sales?' + interval + '&granularity=' + filters.granularity)
  const inventory = useResource('/analytics/inventory')
  const rankings = useResource('/analytics/sales/rankings?' + interval)

  function updateRange(event) {
    event.preventDefault()
    if (!/^\d{4}-\d{2}-\d{2}$/.test(draft.start) || !/^\d{4}-\d{2}-\d{2}$/.test(draft.end)
        || draft.end === '9999-12-31') {
      setRangeError('請輸入有效的起始與結束日期。')
      return
    }
    if (draft.start > draft.end) {
      setRangeError('起始日期必須早於或等於結束日期。')
      return
    }
    setRangeError('')
    setFilters(draft)
  }

  return (
    <div className="dashboard">
      <header className="page-heading dashboard-heading">
        <div><h1>營運總覽</h1><p>已完成訂單 · 台灣時間</p></div>
        {summary.data && <p className="muted">統計時間 {formatTime(summary.data.as_of)}</p>}
      </header>
      <Kpis summary={summary} />
      <Anomalies onNavigate={onNavigate} onReview={summary.retry} />
      <form className="panel dashboard-filters" aria-label="銷售趨勢篩選" onSubmit={updateRange}>
        <div>
          <label>起始日期<input name="start" type="date" required value={draft.start}
            onChange={(event) => setDraft({ ...draft, start: event.target.value })} /></label>
          <label>結束日期<input name="end" type="date" required value={draft.end}
            onChange={(event) => setDraft({ ...draft, end: event.target.value })} /></label>
          <label>時間粒度<select name="granularity" value={draft.granularity}
            onChange={(event) => setDraft({ ...draft, granularity: event.target.value })}>
            {Object.entries(periods).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></label>
          <button className="primary">套用範圍</button>
        </div>
        {rangeError && <p className="error" role="alert">{rangeError}</p>}
      </form>
      <SalesTrend trend={trend} metric={metric} setMetric={setMetric} />
      <div className="dashboard-pair">
        <InventoryDistribution inventory={inventory} />
        <section className="panel">
          <div className="panel-heading"><div><h2>低庫存商品</h2>
            {inventory.data && <p>庫存少於 {inventory.data.low_stock_below} 件 · 前 5 筆</p>}
          </div></div>
          <LoadState {...inventory} />
          {inventory.data && <ProductTable rows={inventory.data.low_stock} onNavigate={onNavigate}
            empty="目前沒有低庫存商品。" />}
        </section>
      </div>
      <div className="dashboard-pair">
        <section className="panel">
          <div className="panel-heading"><h2>熱銷商品</h2></div>
          <LoadState {...rankings} />
          {rankings.data && <ProductTable rows={rankings.data.best_sellers} onNavigate={onNavigate}
            extra empty="這個區間沒有熱銷商品。" />}
        </section>
        <section className="panel">
          <div className="panel-heading"><div><h2>低銷量商品</h2><p>包含區間內零銷量的商品</p></div></div>
          <LoadState {...rankings} />
          {rankings.data && <ProductTable rows={rankings.data.slow_sellers} onNavigate={onNavigate}
            extra empty="目前沒有商品。" />}
        </section>
      </div>
      <InventoryDetails onNavigate={onNavigate} />
    </div>
  )
}
