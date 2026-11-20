import { useState } from 'react'
import { api, formatTime } from '../api.js'
import { LoadState, useResource } from '../components/DataState.jsx'
import { SalesTrendChart } from '../components/SalesTrendChart.jsx'
import { Pagination, usePage } from '../paging.jsx'

const number = new Intl.NumberFormat('zh-TW', { maximumFractionDigits: 2 })
const modelNames = {
  moving_average_14: '14 日移動平均',
  weighted_average_14: '14 日加權移動平均',
  exponential_smoothing: '指數平滑',
}

function ForecastDetail({ run }) {
  const { result } = run
  const all = [...result.history, ...result.forecast]
  const buckets = all.map(({ day, units }) => ({ bucket_start: day, units }))
  const restock = result.restock

  return (
    <section className="panel">
      <div className="panel-heading">
        <div><h2>{run.product_name}</h2><p>{run.sku} · {modelNames[result.model]} · {run.horizon} 天</p></div>
        <span className="muted">{formatTime(run.created_at)}</span>
      </div>
      <div className="panel-body">
        <ul className="forecast-warnings">{result.warnings.map((text) => <li key={text}>{text}</li>)}</ul>
        {restock && <dl className="metric-grid">
          <div><dt>{run.horizon} 天預測需求</dt><dd>{number.format(result.forecast_demand)} 件</dd></div>
          <div><dt>預測時庫存</dt><dd>{number.format(restock.stock)} 件</dd></div>
          <div><dt>庫存可支撐</dt><dd>{restock.cover_days === null ? '無法估算' : number.format(restock.cover_days) + ' 天'}</dd></div>
          <div><dt>預估缺貨日</dt><dd>{restock.stockout_on ?? '無法估算'}</dd></div>
          <div><dt>建議補貨</dt><dd>{number.format(restock.recommended_quantity)} 件</dd></div>
          <div><dt>交期內需求</dt><dd>{number.format(restock.lead_demand)} 件</dd></div>
        </dl>}
        {restock && <p className="muted">交期 {restock.lead_days} 天 · 安全庫存 {restock.safety_stock} 件 · 在途量未知</p>}
        {!all.length && <p>目前沒有完整日的歷史資料。</p>}
        {result.forecast.length > 0 && <ul className="chart-legend">
          <li>歷史實際</li><li className="forecast-series">未來預測</li><li>分界 {run.forecast_start}</li>
        </ul>}
        {!!all.length && <SalesTrendChart title="每日件數" buckets={buckets} metric="units"
          dateLabel={(day) => day.slice(5)} valueLabel={(value) => number.format(value) + ' 件'}
          forecastBoundary={result.forecast.length ? result.history.length : null} />}
        {!!all.length && <details className="trend-data">
          <summary>查看歷史與預測資料表</summary>
          <div className="table-wrap"><table>
            <thead><tr><th>日期</th><th>類型</th><th>件數</th></tr></thead>
            <tbody>{all.map((point, index) => <tr key={point.day}>
              <td>{point.day}</td><td>{index < result.history.length ? '歷史實際' : '未來預測'}</td>
              <td>{number.format(point.units)}</td>
            </tr>)}</tbody>
          </table></div>
        </details>}
        {!!result.scores.length && <details className="trend-data" open>
          <summary>滾動回測結果</summary>
          <div className="table-wrap"><table>
            <thead><tr><th>期間</th><th>模型</th><th>起點數</th><th>MAE</th><th>WAPE</th></tr></thead>
            <tbody>{result.scores.map((score) => <tr key={score.model + score.horizon}>
              <td>{score.horizon} 天</td><td>{modelNames[score.model]}</td><td>{score.origins}</td>
              <td>{number.format(score.mae)}</td><td>{score.wape === null ? '不適用' : number.format(score.wape) + '%'}</td>
            </tr>)}</tbody>
          </table></div>
        </details>}
      </div>
    </section>
  )
}

export function ForecastsPage() {
  const [query, setQuery] = useState('')
  const [productOffset, setProductOffset] = useState(0)
  const [productVersion, setProductVersion] = useState(0)
  const [product, setProduct] = useState(null)
  const [historyOffset, setHistoryOffset] = useState(0)
  const [historyVersion, setHistoryVersion] = useState(0)
  const [selected, setSelected] = useState(null)
  const [created, setCreated] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const products = usePage('/products', { name: query.trim() }, productOffset, productVersion)
  const history = usePage('/forecasts', {}, historyOffset, historyVersion)
  const detail = useResource(selected && selected !== created?.id ? '/forecasts/' + selected : null)

  async function generate(event) {
    event.preventDefault()
    if (!product || busy) return
    const values = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      const run = await api('/forecasts', { method: 'POST', body: {
        product_id: product.id, horizon: Number(values.get('horizon')),
        lead_days: Number(values.get('lead_days')), safety_stock: Number(values.get('safety_stock')),
      } })
      setCreated(run)
      setSelected(run.id)
      setHistoryOffset(0)
      setHistoryVersion((value) => value + 1)
    } catch (error) {
      setError(error.message)
    } finally {
      setBusy(false)
    }
  }

  const run = created?.id === selected ? created : detail.data
  return (
    <div className="dashboard">
      <header className="page-heading dashboard-heading">
        <div><h1>銷量預測與補貨</h1><p>以完整日的已完成訂單估算需求。</p></div>
      </header>
      <section className="panel">
        <div className="panel-heading"><h2>建立預測</h2></div>
        <div className="panel-body">
          <label>搜尋商品名稱<input value={query} maxLength={200} onChange={(event) => {
            setQuery(event.target.value); setProductOffset(0)
          }} /></label>
          <LoadState {...products} retry={() => setProductVersion((value) => value + 1)} />
          {products.data && <>
            <label>選擇商品<select value={products.data.items.some((item) => item.id === product?.id) ? product.id : ''}
              onChange={(event) => setProduct(products.data.items.find((item) => item.id === Number(event.target.value)) ?? null)}>
              <option value="">選擇這一頁的商品</option>
              {products.data.items.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.sku}</option>)}
            </select></label>
            {!products.data.items.length && <p className="muted">找不到符合條件的商品。</p>}
            {products.data.total > products.data.limit && <Pagination page={products.data} onChange={setProductOffset} />}
          </>}
          {product && <p className="muted">已選擇 {product.name} · {product.sku}</p>}
          <form className="operation-filters" onSubmit={generate}>
            <label>預測期間<select name="horizon" defaultValue="7">
              <option value="7">未來 7 天</option><option value="14">未來 14 天</option><option value="30">未來 30 天</option>
            </select></label>
            <label>供應商交期（天）<input type="number" name="lead_days" min="1" max="90" defaultValue="7" required /></label>
            <label>安全庫存（件）<input type="number" name="safety_stock" min="0" max="1000000" defaultValue="5" required /></label>
            <button className="primary" disabled={!product || busy}>{busy ? '計算中…' : '產生預測'}</button>
          </form>
          {error && <p className="error" role="alert">{error}</p>}
        </div>
      </section>
      <LoadState {...detail} />
      {run && <ForecastDetail key={run.id} run={run} />}
      <section className="panel">
        <div className="panel-heading"><h2>預測歷史</h2></div>
        <LoadState {...history} retry={() => setHistoryVersion((value) => value + 1)} />
        {history.data && <>
          {history.data.items.length ? <div className="table-wrap"><table>
            <thead><tr><th>商品</th><th>期間</th><th>建立時間</th><th>詳細</th></tr></thead>
            <tbody>{history.data.items.map((item) => <tr key={item.id}>
              <td>{item.product_name}<small>{item.sku}</small></td><td>{item.horizon} 天</td>
              <td>{formatTime(item.created_at)}</td>
              <td><button type="button" aria-pressed={selected === item.id} onClick={() => setSelected(item.id)}>查看</button></td>
            </tr>)}</tbody>
          </table></div> : <p className="dashboard-notice">尚無預測紀錄。</p>}
          <Pagination page={history.data} onChange={setHistoryOffset} />
        </>}
      </section>
    </div>
  )
}
