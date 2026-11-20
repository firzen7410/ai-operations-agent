import { useEffect, useRef, useState } from 'react'

const margin = { top: 18, right: 16, bottom: 32, left: 59 }
const axisNumber = new Intl.NumberFormat('zh-TW', { maximumFractionDigits: 2, notation: 'compact' })

export function SalesTrendChart({ buckets, title, metric, dateLabel, valueLabel, forecastBoundary = null }) {
  const canvas = useRef(null)
  const [width, setWidth] = useState(0)
  const [active, setActive] = useState(null)

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(canvas.current)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (width <= margin.left + margin.right) return

    const element = canvas.current
    const height = element.clientHeight
    const ratio = window.devicePixelRatio || 1
    element.width = Math.round(width * ratio)
    element.height = Math.round(height * ratio)
    const ctx = element.getContext('2d')
    if (!ctx) return

    const values = buckets.map((bucket) => Number(bucket[metric]))
    const step = Math.max(metric === 'revenue' ? 0.01 : 1, Math.ceil(Math.max(...values) / 4))
    const top = step * 4
    const plotWidth = width - margin.left - margin.right
    const plotHeight = height - margin.top - margin.bottom
    const bottom = height - margin.bottom
    const x = (index) => margin.left + (values.length === 1 ? plotWidth / 2
      : index / (values.length - 1) * plotWidth)
    const y = (value) => bottom - value / top * plotHeight

    ctx.scale(ratio, ratio)
    ctx.font = '12px Microsoft JhengHei, sans-serif'
    ctx.lineWidth = 1
    ctx.textAlign = 'right'
    ctx.textBaseline = 'middle'
    ctx.fillStyle = '#546976'
    ctx.strokeStyle = '#e1e9eb'
    for (let tick = 0; tick <= 4; tick++) {
      const row = y(tick * step)
      ctx.beginPath()
      ctx.moveTo(margin.left, row)
      ctx.lineTo(width - margin.right, row)
      ctx.stroke()
      ctx.fillText(axisNumber.format(tick * step), margin.left - 7, row)
    }

    const labels = Math.min(values.length, width < 500 ? 3 : 6)
    ctx.textBaseline = 'top'
    for (let tick = 0; tick < labels; tick++) {
      const index = labels === 1 ? 0 : Math.round(tick * (values.length - 1) / (labels - 1))
      ctx.textAlign = tick === 0 ? 'left' : tick === labels - 1 ? 'right' : 'center'
      ctx.fillText(dateLabel(buckets[index].bucket_start), x(index), bottom + 8)
    }

    const historyLength = forecastBoundary ?? values.length
    ctx.beginPath()
    ctx.moveTo(x(0), bottom)
    values.slice(0, historyLength).forEach((value, index) => ctx.lineTo(x(index), y(value)))
    ctx.lineTo(x(historyLength - 1), bottom)
    ctx.closePath()
    ctx.fillStyle = '#e5f5ef'
    ctx.fill()

    ctx.beginPath()
    ctx.moveTo(x(0), y(values[0]))
    values.slice(1, historyLength).forEach((value, index) => ctx.lineTo(x(index + 1), y(value)))
    ctx.strokeStyle = '#0d665c'
    ctx.lineWidth = 2.5
    ctx.lineJoin = 'round'
    ctx.stroke()

    if (forecastBoundary !== null) {
      ctx.setLineDash([5, 4])
      ctx.beginPath()
      const boundaryX = (x(forecastBoundary - 1) + x(forecastBoundary)) / 2
      ctx.moveTo(boundaryX, margin.top)
      ctx.lineTo(boundaryX, bottom)
      ctx.lineWidth = 1
      ctx.strokeStyle = '#8b99a3'
      ctx.stroke()

      ctx.beginPath()
      ctx.moveTo(x(forecastBoundary - 1), y(values[forecastBoundary - 1]))
      values.slice(forecastBoundary).forEach((value, index) => ctx.lineTo(x(forecastBoundary + index), y(value)))
      ctx.strokeStyle = '#775c9e'
      ctx.lineWidth = 2.5
      ctx.stroke()
      ctx.setLineDash([])
    }

    if (active !== null && active < values.length) {
      ctx.beginPath()
      ctx.moveTo(x(active), margin.top)
      ctx.lineTo(x(active), bottom)
      ctx.strokeStyle = '#9ac6b9'
      ctx.lineWidth = 1
      ctx.stroke()
    }
    if ((active !== null && active < values.length) || values.length === 1) {
      const index = active ?? 0
      ctx.beginPath()
      ctx.arc(x(index), y(values[index]), 4, 0, Math.PI * 2)
      ctx.fillStyle = forecastBoundary !== null && index >= forecastBoundary ? '#775c9e' : '#0d665c'
      ctx.fill()
    }
  }, [buckets, metric, dateLabel, active, width, forecastBoundary])

  function showNearest(event) {
    const rect = event.currentTarget.getBoundingClientRect()
    const plotWidth = rect.width - margin.left - margin.right
    if (plotWidth <= 0) return
    const ratio = (event.clientX - rect.left - margin.left) / plotWidth
    const index = Math.round(ratio * (buckets.length - 1))
    setActive(Math.max(0, Math.min(index, buckets.length - 1)))
  }

  function moveFocus(event) {
    const last = buckets.length - 1
    switch (event.key) {
      case 'ArrowRight': setActive((index) => Math.min((index ?? -1) + 1, last)); break
      case 'ArrowLeft': setActive((index) => Math.max((index ?? 1) - 1, 0)); break
      case 'Home': setActive(0); break
      case 'End': setActive(last); break
      default: return
    }
    event.preventDefault()
  }

  const selected = active === null ? null : buckets[active]

  return (
    <div className="sales-chart">
      <div className="chart-caption">
        <span>{title}</span>
        {selected && <span className="chart-tooltip" role="status">
          {dateLabel(selected.bucket_start)} · {forecastBoundary !== null && (active >= forecastBoundary ? '預測 ' : '實際 ')}
          {valueLabel(selected[metric])}
        </span>}
      </div>
      <canvas
        ref={canvas}
        tabIndex={0}
        aria-label={title + '趨勢圖，使用方向鍵查看各時間點，下方也有資料表'}
        onPointerMove={showNearest}
        onPointerLeave={() => setActive(null)}
        onFocus={() => setActive((index) => index ?? 0)}
        onBlur={() => setActive(null)}
        onKeyDown={moveFocus}
      />
    </div>
  )
}
