import { useState } from 'react'
import { api, formatTime } from '../api.js'
import { LoadState } from '../components/DataState.jsx'
import { offsetDay } from '../dates.js'
import { Pagination, usePage } from '../paging.jsx'

const suggestions = [
  '找出庫存低於 10 件，且最近 30 天銷量超過 20 件的商品，並提供補貨建議。',
  '列出目前庫存低於 10 件的商品。',
  '彙總最近 30 天已完成訂單的銷量與銷售額。',
]

const toolNames = {
  get_low_stock_products: '低庫存商品',
  get_sales_summary: '銷售統計',
  get_sales_trend: '銷量趨勢',
  get_sales_growth: '銷量成長排行',
  calculate_restock: '補貨計算',
}

const runLabels = { running: '進行中', completed: '已完成', failed: '失敗' }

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

function RunLookup({ onOpen }) {
  const [id, setId] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function open(event) {
    event.preventDefault()
    const runId = id.trim()
    if (!runId || loading) return
    setLoading(true)
    setError('')
    try {
      await onOpen(runId)
      setId('')
    } catch (error) {
      setError(error.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <form className="run-lookup" onSubmit={open}>
      <label htmlFor="run-lookup-id">開啟既有執行紀錄</label>
      <div>
        <input
          id="run-lookup-id" placeholder="執行 ID" value={id} maxLength={36}
          onChange={(event) => setId(event.target.value)}
        />
        <button disabled={loading || !id.trim()}>{loading ? '載入中…' : '開啟'}</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  )
}

function RunDetails({ run, pending, onOpen, collapsed, onToggle }) {
  return (
    <aside className="panel run-panel" aria-label="執行紀錄">
      <div className="panel-heading"><h2>執行追蹤</h2>
        <button type="button" aria-expanded={!collapsed} aria-controls="run-trace" onClick={onToggle}>
          {collapsed ? '展開' : '收合'}
        </button>
      </div>
      <div id="run-trace" hidden={collapsed}>
      <RunLookup onOpen={onOpen} />
      {pending && <p role="status" className="side-note">正在等待 Agent 回覆。</p>}
      {!pending && !run && <p className="side-note">送出問題後，這裡會顯示工具執行紀錄。</p>}
      {run && (
        <div className="run-content">
          <div className="run-meta">
            <span className={`status ${run.status}`}>{runLabels[run.status]}</span>
          </div>
          <p className="run-id">執行 ID <code>{run.id}</code></p>
          <dl className="trace-meta">
            <div><dt>開始</dt><dd>{formatTime(run.created_at)}</dd></div>
            <div><dt>結束</dt><dd>{formatTime(run.completed_at)}</dd></div>
            <div><dt>Provider</dt><dd>{run.provider ?? '未知'}</dd></div>
            <div><dt>Model</dt><dd>{run.model ?? '未知'}</dd></div>
          </dl>
          {run.token_usage
            ? <details className="tokens"><summary>Token 用量 · {run.token_usage.totals.total_tokens.toLocaleString('zh-TW')}</summary>
                <ul>{run.token_usage.rounds.map((round) => <li key={round.round}>
                  第 {round.round} 輪 · 輸入 {round.prompt_tokens} · 輸出 {round.completion_tokens} · 共 {round.total_tokens}
                </li>)}</ul>
              </details>
            : <p className="muted">Token 用量未知</p>}
          <ol className="tools">
            {run.tool_executions.map((step, index) => (
              <li key={step.id}>
                <details>
                  <summary>
                    <span>{index + 1}. {Object.hasOwn(toolNames, step.tool_name) ? toolNames[step.tool_name] : step.tool_name}</span>
                    <span className={`status ${step.status}`}>{step.status === 'success' ? '成功' : '失敗'}</span>
                  </summary>
                  <p className="muted"><code>{step.tool_name}</code> · {step.duration_ms === null
                    ? '耗時未知' : step.duration_ms.toLocaleString('zh-TW') + ' ms'} · {formatTime(step.created_at)}</p>
                  {step.error_message && <p className="error" role="status">{step.error_message}</p>}
                  {step.arguments && <><h3>參數</h3><pre>{JSON.stringify(step.arguments, null, 2)}</pre></>}
                  {step.result && <><h3>結果</h3><pre>{JSON.stringify(step.result, null, 2)}</pre></>}
                </details>
              </li>
            ))}
          </ol>
          {run.tool_executions.length === 0 && <p className="muted">這次執行沒有呼叫工具。</p>}
          {run.response && <section className="trace-response"><h3>最終回答</h3><p className="response">{run.response}</p></section>}
          {run.error_message && <p className="error" role="alert">{run.error_message}</p>}
        </div>
      )}
      </div>
    </aside>
  )
}

function RunHistory({ version, onOpen, selected }) {
  const [offset, setOffset] = useState(0)
  const [filters, setFilters] = useState({})
  const [refresh, setRefresh] = useState(0)
  const [loadingId, setLoadingId] = useState(null)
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

  async function inspect(id) {
    setLoadingId(id)
    setError('')
    try {
      await onOpen(id)
    } catch (error) {
      setError(error.message)
    } finally {
      setLoadingId(null)
    }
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
            {Object.entries(toolNames).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></label>
          <label>Provider<input name="provider" maxLength={32} placeholder="groq" pattern="[a-z][a-z0-9_\-]{0,31}" /></label>
          <button className="primary">篩選</button>
        </form>
        {error && <p className="error" role="alert">{error}</p>}
      </div>
      <LoadState {...resource} retry={() => setRefresh((value) => value + 1)} />
      {resource.data && <>
        {resource.data.items.length ? <div className="table-wrap"><table>
          <thead><tr><th>問題</th><th>開始時間</th><th>狀態</th><th>Provider</th><th>追蹤</th></tr></thead>
          <tbody>{resource.data.items.map((run) => <tr key={run.id}>
            <td className="history-question">{run.user_message}</td><td>{formatTime(run.created_at)}</td>
            <td><span className={`status ${run.status}`}>{runLabels[run.status]}</span></td>
            <td>{run.provider ?? '未知'}</td>
            <td><button type="button" aria-pressed={selected === run.id} disabled={loadingId !== null}
              onClick={() => inspect(run.id)}>{loadingId === run.id ? '載入中…' : '查看'}</button></td>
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
  const [selected, setSelected] = useState(null)
  const [archived, setArchived] = useState(null)
  const [collapsed, setCollapsed] = useState(false)
  const [historyVersion, setHistoryVersion] = useState(0)
  const busy = turns.some((turn) => turn.pending)
  const inspected = turns.find((turn) => turn.localId === selected || turn.run?.id === selected)

  async function openRun(runId) {
    const run = await api(`/agent/runs/${encodeURIComponent(runId)}`)
    setArchived(run)
    setSelected(run.id)
    setCollapsed(false)
  }

  async function submit(event) {
    event.preventDefault()
    const question = message.trim()
    if (!question || busy) return

    const localId = turns.length
    setTurns((current) => [...current, { localId, question, pending: true }])
    setSelected(localId)
    setCollapsed(false)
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
      <header className="page-heading dashboard-heading"><h1>AI 執行中心</h1><p>查詢庫存、銷售趨勢與補貨建議。</p></header>
      <div className="agent-grid">
        <section className="panel chat" aria-label="對話">
          <div className="panel-heading"><div><h2>營運對話</h2><p>每次提問會建立一筆獨立的執行紀錄</p></div></div>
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
                  {turn.pending && <p role="status">正在查詢與整理結果…</p>}
                  {turn.error && <p className="error" role="alert">{turn.error}</p>}
                  {turn.run?.error_message && <p className="error" role="alert">{turn.run.error_message}</p>}
                  {turn.run?.response && <p className="response">{turn.run.response}</p>}
                  {turn.run?.tool_executions
                    .filter((step) => step.tool_name === 'calculate_restock' && Array.isArray(step.result?.items))
                    .map((step) => <RestockTable key={step.id} result={step.result} />)}
                  {turn.run && (
                    <button type="button" className="text-button" onClick={() => {
                      setSelected(turn.localId); setCollapsed(false)
                    }}>
                      查看此筆執行紀錄
                    </button>
                  )}
                </div>
              </article>
            ))}
          </div>
          <form className="composer" onSubmit={submit}>
            <label htmlFor="agent-message">輸入營運問題</label>
            <textarea
              id="agent-message" rows="3" maxLength={2000} value={message}
              placeholder="例如，哪些商品需要補貨？"
              onChange={(event) => setMessage(event.target.value)}
            />
            <div className="composer-actions">
              <span className="muted">{message.length} / 2000</span>
              <button className="primary" disabled={busy || !message.trim()}>{busy ? '查詢中…' : '送出問題'}</button>
            </div>
          </form>
        </section>
        <RunDetails run={archived?.id === selected ? archived : inspected?.run} pending={inspected?.pending}
          onOpen={openRun} collapsed={collapsed} onToggle={() => setCollapsed((value) => !value)} />
      </div>
      {active && <RunHistory version={historyVersion} onOpen={openRun} selected={inspected?.run?.id ?? selected} />}
    </div>
  )
}
