import { useState } from 'react'
import { api, formatTime } from '../api.js'
import { LoadState, useResource } from '../components/DataState.jsx'
import { offsetDay } from '../dates.js'
import { Pagination, usePage } from '../paging.jsx'

const suggestions = [
  '交期 10 天、安全庫存 5 件，幫我列出最急著補貨的 3 個商品。',
  '找出最近 7 天銷量成長最快的商品。',
  '彙總最近 30 天的銷量與銷售額。',
]

const runLabels = { running: '進行中', completed: '已完成', failed: '失敗' }
const wholeNumber = new Intl.NumberFormat('zh-TW')

function RestockTable({ result }) {
  return (
    <section className="restock" aria-label="補貨建議">
      <h3>補貨建議</h3>
      <p className="muted">提前期 {result.lead_time_days} 天 · 安全庫存 {result.safety_stock} 件</p>
      {result.items.length === 0 ? <p>這一頁沒有符合條件的商品。</p> : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>商品</th><th>庫存</th><th>銷量</th><th>建議量</th></tr></thead>
            <tbody>
              {result.items.map((item) => (
                <tr key={item.product_id}>
                  <td>{item.name}<small>{item.sku}</small></td>
                  <td>{item.stock}</td><td>{item.units_sold}</td>
                  <td><strong>{item.recommended_quantity}</strong></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {result.total > result.items.length && (
        <p className="muted">本次顯示 {result.items.length} 筆，共 {result.total} 筆。</p>
      )}
    </section>
  )
}

function RestockPriorityTable({ result }) {
  return (
    <section className="restock restock-priorities" aria-label="補貨優先清單">
      <h3>補貨優先清單</h3>
      <p className="muted">交期 {result.lead_days} 天 · 安全庫存 {result.safety_stock} 件 · 預估到貨 {result.arrival_on}</p>
      <p className="muted">銷售期間 {result.history_start} 至 {result.as_of}（不含截止日）</p>
      {result.items.length > 0 ? <>
        <p className="muted">先列到貨前可能缺貨的商品，再依預估缺貨日及交期內缺口排序。</p>
        <div className="table-wrap">
          <table>
            <thead><tr>
              <th scope="col">順位</th><th scope="col">商品</th><th scope="col">庫存</th><th scope="col">近 14 天銷量</th>
              <th scope="col">預估缺貨日</th><th scope="col">交期內缺口</th><th scope="col">建議補貨</th>
            </tr></thead>
            <tbody>
              {result.items.map((item, index) => (
                <tr key={item.product_id}>
                  <td>{index + 1}</td><td>{item.name}<small>{item.sku}</small></td>
                  <td>{wholeNumber.format(item.stock)}</td><td>{wholeNumber.format(item.recent_units)}</td>
                  <td>
                    {item.stockout_on ?? '無法估算'}
                    {item.stockout_before_arrival && <small className="restock-risk">到貨前可能缺貨</small>}
                  </td>
                  <td>{wholeNumber.format(item.lead_shortfall)}</td>
                  <td><strong>{wholeNumber.format(item.recommended_quantity)}</strong></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted">顯示 {result.items.length} 項，共 {result.total} 項建議補貨。</p>
      </> : <p>目前沒有可列入優先清單的商品。</p>}
      {result.insufficient_history_count > 0 && (
        <details>
          <summary>{result.insufficient_history_count} 項商品缺少 14 天歷史資料</summary>
          <ul>
            {result.insufficient_history.map((item) => (
              <li key={item.product_id}>{item.name} · {item.sku} · 可觀察 {item.observed_days} 天</li>
            ))}
          </ul>
          {result.insufficient_history_count > result.insufficient_history.length &&
            <p className="muted">顯示前 {result.insufficient_history.length} 項。</p>}
        </details>
      )}
      {result.no_recent_sales_count > 0 && <p className="muted">{result.no_recent_sales_count} 項商品近 14 天銷量為零。</p>}
    </section>
  )
}

function AgentToolsAndUsage({ tools, turn }) {
  const usage = turn?.run?.token_usage
  const model = turn?.run?.model
  return (
    <aside className="agent-sidebar">
      <section className="panel" aria-labelledby="agent-usage-heading">
        <div className="panel-heading"><h2 id="agent-usage-heading">本次 Token 用量</h2></div>
        <div className="panel-body" aria-live="polite">
          {turn?.pending && <p className="muted">等待模型回報用量…</p>}
          {!turn && <p className="muted">送出問題後顯示用量。</p>}
          {turn && !turn.pending && !usage && <p className="muted">本次未取得 Token 用量。</p>}
          {usage && <>
            {model && <p className="muted">{model}</p>}
            <dl className="agent-token-counts">
              <div><dt>總計</dt><dd>{wholeNumber.format(usage.totals.total_tokens)}</dd></div>
              <div><dt>輸入</dt><dd>{wholeNumber.format(usage.totals.prompt_tokens)}</dd></div>
              <div><dt>輸出</dt><dd>{wholeNumber.format(usage.totals.completion_tokens)}</dd></div>
            </dl>
            {usage.complete === false && <p className="muted">部分模型請求缺少用量，以上為已回報的小計。</p>}
          </>}
        </div>
      </section>
      <section className="panel" aria-labelledby="agent-tools-heading">
        <div className="panel-heading"><h2 id="agent-tools-heading">AI 可用工具</h2></div>
        <LoadState {...tools} />
        {tools.data?.length === 0 && <p className="dashboard-notice">目前沒有註冊工具。</p>}
        {tools.data?.length > 0 && <ul className="agent-tool-list">
          {tools.data.map((tool) => (
            <li key={tool.name}>
              <strong>{tool.label}</strong>
              <code>{tool.name}</code>
              <p className="muted">{tool.description}</p>
            </li>
          ))}
        </ul>}
      </section>
    </aside>
  )
}

function RunHistory({ version, tools }) {
  const [offset, setOffset] = useState(0)
  const [filters, setFilters] = useState({})
  const [refresh, setRefresh] = useState(0)
  const [error, setError] = useState('')
  const resource = usePage('/agent/runs', filters, offset, version + refresh)

  function search(event) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.currentTarget))
    if ((values.start && values.end && values.start > values.end) || values.end === '9999-12-31') {
      setError('請輸入有效的日期區間。')
      return
    }
    setError('')
    setOffset(0)
    setFilters({
      status: values.status, provider: values.provider, tool_name: values.tool_name,
      start: values.start ? values.start + 'T00:00:00+08:00' : '',
      end: values.end ? offsetDay(values.end, 1) + 'T00:00:00+08:00' : '',
    })
  }

  return (
    <section className="panel" aria-labelledby="run-history-title">
      <div className="panel-heading"><h2 id="run-history-title">執行歷史</h2></div>
      <div className="panel-body">
        <form className="operation-filters" onSubmit={search}>
          <label>起始日<input name="start" type="date" /></label>
          <label>結束日<input name="end" type="date" /></label>
          <label>狀態<select name="status"><option value="">全部</option>
            {Object.entries(runLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></label>
          <label>工具<select name="tool_name"><option value="">全部</option>
            {tools.map((tool) => <option key={tool.name} value={tool.name}>{tool.label}</option>)}
          </select></label>
          <label>Provider<input name="provider" maxLength={32} placeholder="groq" pattern="[a-z][a-z0-9_\-]{0,31}" /></label>
          <button className="primary">篩選</button>
        </form>
        {error && <p className="error" role="alert">{error}</p>}
      </div>
      <LoadState {...resource} retry={() => setRefresh((value) => value + 1)} />
      {resource.data && <>
        {resource.data.items.length ? <div className="table-wrap"><table>
          <thead><tr><th>問題</th><th>開始時間</th><th>狀態</th><th>Provider</th><th>Token 用量</th></tr></thead>
          <tbody>{resource.data.items.map((run) => <tr key={run.id}>
            <td className="history-question">{run.user_message}</td><td>{formatTime(run.created_at)}</td>
            <td><span className={`status ${run.status}`}>{runLabels[run.status]}</span></td>
            <td>{run.provider ?? '未知'}</td>
            <td>{run.token_usage ? wholeNumber.format(run.token_usage.totals.total_tokens) : '未知'}
              {run.token_usage?.complete === false && '（部分回報）'}
            </td>
          </tr>)}</tbody>
        </table></div> : <p className="dashboard-notice">目前沒有符合條件的執行紀錄。</p>}
        <Pagination page={resource.data} onChange={setOffset} />
      </>}
    </section>
  )
}

export function AgentPage({ active = true }) {
  const [message, setMessage] = useState('')
  const [turns, setTurns] = useState([])
  const [historyVersion, setHistoryVersion] = useState(0)
  const tools = useResource(active ? '/agent/tools' : null)
  const latestTurn = turns.at(-1)
  const busy = Boolean(latestTurn?.pending)

  async function submit(event) {
    event.preventDefault()
    const question = message.trim()
    if (!question || busy) return

    const localId = turns.length
    setTurns((current) => [...current, { localId, question, pending: true }])
    setMessage('')
    try {
      const run = await api('/agent/runs', { method: 'POST', body: { message: question } })
      setTurns((current) => current.map((turn) =>
        turn.localId === localId ? { ...turn, pending: false, run } : turn
      ))
      setHistoryVersion((value) => value + 1)
    } catch (error) {
      setTurns((current) => current.map((turn) =>
        turn.localId === localId ? { ...turn, pending: false, error: error.message } : turn
      ))
    }
  }

  return (
    <div className="dashboard">
      <header className="page-heading dashboard-heading"><h1>AI 執行中心</h1><p>規劃補貨優先順序，並分析銷量與庫存。</p></header>
      <div className="agent-grid">
        <section className="panel chat" aria-label="對話">
          <div className="panel-heading"><h2>營運對話</h2></div>
          <div className="chat-body" aria-live="polite">
            {turns.length === 0 && (
              <div className="empty-chat">
                <div className="chat-mark" aria-hidden="true">✦</div>
                <h3>今天想查詢什麼？</h3>
                <ul className="suggestions">
                  {suggestions.map((question) => (
                    <li key={question}><button type="button" onClick={() => setMessage(question)}>{question}</button></li>
                  ))}
                </ul>
              </div>
            )}
            {turns.map((turn) => (
              <article className="turn" key={turn.localId}>
                <p className="question">{turn.question}</p>
                <div className="answer">
                  {turn.pending && <p role="status">正在分析與整理結果…</p>}
                  {turn.error && <p className="error" role="alert">{turn.error}</p>}
                  {turn.run?.error_message && <p className="error" role="alert">{turn.run.error_message}</p>}
                  {turn.run?.response && <p className="response">{turn.run.response}</p>}
                  {turn.run?.tool_executions
                    .filter((step) => step.tool_name === 'prioritize_restock' && Array.isArray(step.result?.items))
                    .map((step) => <RestockPriorityTable key={step.id} result={step.result} />)}
                  {turn.run?.tool_executions
                    .filter((step) => step.tool_name === 'calculate_restock' && Array.isArray(step.result?.items))
                    .map((step) => <RestockTable key={step.id} result={step.result} />)}
                </div>
              </article>
            ))}
          </div>
          <form className="composer" onSubmit={submit}>
            <label htmlFor="agent-message">輸入營運問題</label>
            <textarea
              id="agent-message" rows="3" maxLength={2000} value={message}
              placeholder="例如，交期 10 天時應優先補貨哪些商品？"
              onChange={(event) => setMessage(event.target.value)}
            />
            <div className="composer-actions">
              <span className="muted">{message.length} / 2000</span>
              <button className="primary" disabled={busy || !message.trim()}>{busy ? '查詢中…' : '送出問題'}</button>
            </div>
          </form>
        </section>
        <AgentToolsAndUsage tools={tools} turn={latestTurn} />
      </div>
      {active && <RunHistory version={historyVersion} tools={tools.data ?? []} />}
    </div>
  )
}
