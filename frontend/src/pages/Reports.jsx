import { useState } from 'react'
import { formatTime } from '../api.js'
import { anomalyLabels } from '../components/Anomalies.jsx'
import { LoadState, useResource } from '../components/DataState.jsx'
import { SalesTrendChart } from '../components/SalesTrendChart.jsx'
import { offsetDay } from '../dates.js'
import { Pagination, usePage } from '../paging.jsx'

const statusLabels = { pending: '等待摘要', completed: '已完成', summary_failed: '摘要失敗' }
const number = new Intl.NumberFormat('zh-TW')
const money = new Intl.NumberFormat('zh-TW', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const percent = new Intl.NumberFormat('zh-TW', { maximumFractionDigits: 2, signDisplay: 'exceptZero' })
const weekLabel = (item) => item.period_start + ' 至 ' + offsetDay(item.period_end, -1)

function ReportProducts({ title, rows, isSales }) {
  return (
    <section>
      <h3>{title}</h3>
      {!rows.length ? <p className="muted">沒有符合條件的商品。</p> : <div className="table-wrap"><table>
        <thead><tr><th>商品</th><th>{isSales ? '銷量' : '庫存'}</th>{isSales && <th>營收</th>}</tr></thead>
        <tbody>{rows.map((item) => <tr key={item.product_id}>
          <td>{item.name}<small>{item.sku}</small></td>
          <td>{number.format(isSales ? item.units_sold : item.stock)}</td>
          {isSales && <td>{money.format(item.revenue)}</td>}
        </tr>)}</tbody>
      </table></div>}
    </section>
  )
}

function ReportDetail({ report }) {
  const metrics = report.metrics
  const rows = [
    ['營收', 'revenue', 'revenue_pct', money], ['銷售件數', 'units_sold', 'units_pct', number],
    ['完成訂單', 'order_count', 'orders_pct', number],
  ]
  const [metric, setMetric] = useState('revenue')
  const base = '/api/reports/' + report.id + '/export?format='
  return (
    <article className="panel report-detail">
      <div className="panel-heading">
        <div><h2>營運週報</h2><p>{weekLabel(report)} · {statusLabels[report.status]}</p></div>
        <div className="button-row report-actions">
          <a href={base + 'pdf'} download>PDF 匯出</a>
          <a href={base + 'xlsx'} download>Excel 匯出</a>
          <button type="button" onClick={() => window.print()}>列印</button>
        </div>
      </div>
      <div className="panel-body report-sections">
        <section>
          <h3>本週與上週</h3>
          <div className="table-wrap"><table>
            <thead><tr><th>指標</th><th>本週</th><th>上週</th><th>變化</th></tr></thead>
            <tbody>{rows.map(([label, key, change, formatter]) => <tr key={key}>
              <th scope="row">{label}</th>
              <td>{formatter.format(metrics.current[key])}</td><td>{formatter.format(metrics.previous[key])}</td>
              <td>{metrics.comparison[change] === null ? '無法比較' : percent.format(metrics.comparison[change]) + '%'}</td>
            </tr>)}</tbody>
          </table></div>
        </section>
        <section>
          <div className="report-heading"><h3>每日銷售</h3>
            <div className="chart-metrics" aria-label="週報指標">
              <button type="button" aria-pressed={metric === 'revenue'} onClick={() => setMetric('revenue')}>營收</button>
              <button type="button" aria-pressed={metric === 'units_sold'} onClick={() => setMetric('units_sold')}>銷售件數</button>
            </div>
          </div>
          <SalesTrendChart title={metric === 'revenue' ? '營收' : '銷售件數'}
            buckets={metrics.daily.map((point) => ({ ...point, bucket_start: point.day }))}
            metric={metric} dateLabel={(day) => day.slice(5)}
            valueLabel={(value) => (metric === 'revenue' ? money : number).format(value)} />
          <details className="trend-data"><summary>查看每日明細</summary>
            <div className="table-wrap"><table>
              <thead><tr><th>日期</th><th>銷售件數</th><th>營收</th></tr></thead>
              <tbody>{metrics.daily.map((point) => <tr key={point.day}>
                <td>{point.day}</td><td>{number.format(point.units_sold)}</td><td>{money.format(point.revenue)}</td>
              </tr>)}</tbody>
            </table></div>
          </details>
        </section>
        <ReportProducts title="熱銷商品" rows={metrics.best_sellers} isSales />
        <div>
          <ReportProducts title="低庫存商品" rows={metrics.low_stock} />
          <p className="muted">取樣時間 {formatTime(metrics.inventory_as_of)}</p>
        </div>
        <section>
          <h3>本週異常 · {metrics.anomaly_count} 件</h3>
          {!metrics.anomalies.length ? <p className="muted">本週沒有新偵測到的事件。</p> : <div className="table-wrap"><table>
            <thead><tr><th>商品</th><th>異常</th><th>嚴重度</th><th>偵測時間</th></tr></thead>
            <tbody>{metrics.anomalies.map((item) => <tr key={item.id}>
              <td>{item.product_name}<small>{item.sku}</small></td><td>{anomalyLabels[item.kind]}</td>
              <td>{item.severity === 'high' ? '高' : '中'}</td><td>{formatTime(item.detected_at)}</td>
            </tr>)}</tbody>
          </table></div>}
          {metrics.anomaly_count > metrics.anomalies.length && <p className="muted">顯示最近 {metrics.anomalies.length} 筆事件。</p>}
        </section>
        <section>
          <h3>AI 摘要與建議</h3>
          <p className="narrative">{report.ai_summary || report.error_message || '等待生成摘要。'}</p>
          {report.provider && <p className="muted">{report.provider} · {report.model ?? '未知模型'} · {formatTime(report.generated_at)}</p>}
        </section>
      </div>
    </article>
  )
}

export function ReportsPage() {
  const [offset, setOffset] = useState(0)
  const [version, setVersion] = useState(0)
  const [filters, setFilters] = useState({})
  const [selected, setSelected] = useState(null)
  const [error, setError] = useState('')
  const history = usePage('/reports', filters, offset, version)
  const id = selected ?? history.data?.items[0]?.id
  const detail = useResource(id ? '/reports/' + id : null)

  function search(event) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.currentTarget))
    if ((values.start && values.end && values.start > values.end) || values.end === '9999-12-31') {
      setError('請輸入有效的日期區間。')
      return
    }
    setError('')
    setSelected(null)
    setOffset(0)
    setFilters({ ...values, end: values.end ? offsetDay(values.end, 1) : '' })
  }

  return (
    <div className="dashboard report-page">
      <header className="page-heading dashboard-heading"><h1>營運報告</h1><p>查閱每週的銷售統計與營運建議。</p></header>
      <section className="panel report-list">
        <div className="panel-heading"><h2>報告歷史</h2></div>
        <div className="panel-body">
          <form className="operation-filters" onSubmit={search}>
            <label>起始日<input name="start" type="date" /></label>
            <label>結束日<input name="end" type="date" /></label>
            <label>狀態<select name="status"><option value="">全部</option>
              {Object.entries(statusLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select></label>
            <button className="primary">篩選</button>
          </form>
          {error && <p className="error" role="alert">{error}</p>}
        </div>
        <LoadState {...history} retry={() => setVersion((value) => value + 1)} />
        {history.data && <>
          {history.data.items.length ? <div className="table-wrap"><table>
            <thead><tr><th>報告期間</th><th>狀態</th><th>統計建立時間</th><th>詳細</th></tr></thead>
            <tbody>{history.data.items.map((item) => <tr key={item.id}>
              <td>{weekLabel(item)}</td><td>{statusLabels[item.status]}</td><td>{formatTime(item.created_at)}</td>
              <td><button type="button" aria-pressed={id === item.id} onClick={() => setSelected(item.id)}>查看</button></td>
            </tr>)}</tbody>
          </table></div> : <p className="dashboard-notice">沒有符合條件的營運週報。</p>}
          <Pagination page={history.data} onChange={(value) => { setSelected(null); setOffset(value) }} />
        </>}
      </section>
      <LoadState {...detail} />
      {detail.data && <ReportDetail key={detail.data.id} report={detail.data} />}
    </div>
  )
}
