import { useCallback, useMemo, useState } from 'react'
import { fmt, hhmm, price, percent, safeUrl } from './ui.jsx'

const STEP = 5 * 60 * 1000
const LEFT = 56
const RIGHT = 12
const MAX_DOTS = 150
const LISTED_NEWS = 10

function useWidth() {
  const [width, setWidth] = useState(600)
  const ref = useCallback((node) => {
    if (!node) return undefined
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)))
    observer.observe(node)
    return () => observer.disconnect()
  }, [])
  return [ref, width]
}

const kind = (f) => (f.label == null ? 'pending' : f.label ? 'up' : 'down')

// Gắn mỗi tin vào kỳ đầu tiên sau giờ đăng; bỏ qua tin rơi vào chỗ thiếu dữ liệu.
function placeNews(rows, news) {
  const placed = new Map()
  const times = rows.map((f) => Date.parse(f.base_at))
  for (const article of news) {
    const published = Date.parse(article.published_at)
    const index = times.findIndex((time) => time >= published)
    if (index < 0 || times[index] - published > STEP * 1.5) continue
    placed.set(index, [...(placed.get(index) || []), article])
  }
  return placed
}

// Một trục cho một biểu đồ; đường bị ngắt ở chỗ thiếu kỳ.
function Line({ title, rows, value, domain, ticks, format, width, active, setActive, mid, dots, markers }) {
  const height = 180
  const [min, max] = domain
  const x = (i) => LEFT + (rows.length === 1 ? 0.5 : i / (rows.length - 1)) * (width - LEFT - RIGHT)
  const y = (v) => 10 + ((max - v) / (max - min || 1)) * (height - 40)
  // Di chuột chỉ đổi con trỏ, nên đường vẽ được giữ lại giữa các lần render.
  const path = useMemo(() => rows.map((f, i) => {
    const gap = i === 0 || Date.parse(f.base_at) - Date.parse(rows[i - 1].base_at) > STEP * 1.5
    return (gap ? 'M' : 'L') + x(i) + ' ' + y(value(f))
  }).join(' '), [rows, width, min, max]) // x, y, value chỉ phụ thuộc các giá trị này
  const slot = (width - LEFT - RIGHT) / Math.max(rows.length - 1, 1)
  // offsetX không buộc trình duyệt tính lại bố cục như getBoundingClientRect.
  const pick = (e) => setActive(Math.min(rows.length - 1,
    Math.max(0, Math.round((e.nativeEvent.offsetX - LEFT) / slot))))
  return (
    <>
      <h3>{title}</h3>
      <svg className="chart" height={height} role="img" aria-label={title + '. Số liệu đầy đủ ở bảng Dự báo cũ.'}
        viewBox={'0 0 ' + width + ' ' + height} onPointerLeave={() => setActive(null)}
        onPointerMove={pick} onPointerDown={pick}>
        {ticks.map((t) => (
          <g key={t}>
            <line className={t === mid ? 'mid' : 'grid-line'} x1={LEFT} x2={width - RIGHT} y1={y(t)} y2={y(t)} />
            <text x={LEFT - 6} y={y(t) + 4} textAnchor="end">{format(t)}</text>
          </g>
        ))}
        <path className="series" d={path} />
        {dots && rows.length <= MAX_DOTS && rows.map((f, i) => <circle key={f.forecast_id} className={kind(f)} cx={x(i)} cy={y(value(f))} r="4.5" />)}
        {active != null && <line className="cursor" x1={x(active)} x2={x(active)} y1="10" y2={height - 30} />}
        {(!dots || rows.length > MAX_DOTS) && active != null && <circle className="up" cx={x(active)} cy={y(value(rows[active]))} r="5" />}
        <text x={LEFT} y={height - 8}>{hhmm(rows[0].base_at)}</text>
        <text x={width - RIGHT} y={height - 8} textAnchor="end">{hhmm(rows.at(-1).base_at)}</text>
        {markers && [...markers.keys()].map((i) => (
          <path key={i} className="news-mark" d={'M' + x(i) + ' ' + (height - 30) + 'l6 9h-12z'} />
        ))}
      </svg>
    </>
  )
}

export default function Charts({ items, news }) {
  const [ref, width] = useWidth()
  const [active, setActive] = useState(null)
  const rows = useMemo(() => [...items].reverse(), [items])
  const markers = useMemo(() => placeNews(rows, news), [rows, news])
  const graded = rows.filter((f) => f.label != null)
  const sided = graded.filter((f) => Number(f.prob_up) !== 0.5)
  const hits = sided.filter((f) => (Number(f.prob_up) > 0.5) === Boolean(f.label)).length
  const brier = graded.reduce((sum, f) => sum + (Number(f.prob_up) - f.label) ** 2, 0) / graded.length

  const probs = rows.map((f) => Number(f.prob_up) * 100)
  const half = Math.min(50, Math.max(10, Math.ceil(Math.max(...probs.map((p) => Math.abs(p - 50))) / 5) * 5))
  const closes = rows.map((f) => Number(f.base_close))
  const low = Math.min(...closes)
  const high = Math.max(...closes)
  const pad = (high - low) * 0.1 || 1
  const current = active != null ? rows[Math.min(active, rows.length - 1)] : rows.at(-1)
  const index = active == null ? null : Math.min(active, rows.length - 1)

  const onKeyDown = (e) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
    if (!move) return
    e.preventDefault()
    setActive((i) => Math.min(rows.length - 1, Math.max(0, (i ?? rows.length - 1) + move)))
  }

  return (
    <>
      <div className="stats">
        <div><span className="muted">Đúng hướng</span><strong>{sided.length ? percent(hits / sided.length) : '—'}</strong><span className="muted">{hits}/{sided.length} dự báo đã chấm</span></div>
        <div><span className="muted">Brier score</span><strong>{graded.length ? brier.toFixed(3).replace('.', ',') : '—'}</strong><span className="muted">thấp hơn là tốt; đoán 50% được 0,250</span></div>
        <div><span className="muted">Số dự báo</span><strong>{rows.length}</strong><span className="muted">{rows.length - graded.length} chờ chấm</span></div>
      </div>
      {graded.length < 30 && <p className="muted">Mẫu dưới 30 dự báo đã chấm, chưa đủ để kết luận về chất lượng mô hình.</p>}
      <div ref={ref} tabIndex={0} role="group" aria-label="Biểu đồ, dùng phím mũi tên trái phải để xem từng kỳ" onKeyDown={onKeyDown}>
        <p className="readout" aria-live={active == null ? 'off' : 'polite'}>
          <strong>{fmt(current.base_at)}</strong> · xác suất tăng {percent(current.prob_up)} · giá gốc {price(current.base_close)} ·{' '}
          {current.label == null ? 'chờ chấm' : current.label ? 'thực tế tăng' : 'thực tế không tăng'}
          {index != null && markers.get(index)?.map((a) => ' · tin: ' + a.title).join('')}
        </p>
        <Line title="Xác suất tăng theo từng kỳ" rows={rows} value={(f) => Number(f.prob_up) * 100}
          domain={[50 - half, 50 + half]} ticks={[50 - half, 50, 50 + half]} mid={50} dots
          format={(v) => v + '%'} width={width} active={index} setActive={setActive} />
        <div className="legend">
          <span><i className="up" />Thực tế tăng</span><span><i />Thực tế không tăng</span><span><i className="pending" />Chờ chấm</span>
        </div>
        <Line title="Giá gốc PAXG (USDT)" rows={rows} value={(f) => Number(f.base_close)}
          domain={[low - pad, high + pad]} ticks={[low, high]} format={price} width={width} active={index} setActive={setActive} markers={markers} />
        <p className="muted">Các kỳ xếp theo thứ tự; đường ngắt ở nơi thiếu kỳ. Tam giác đánh dấu lúc có tin liên quan; giá đổi quanh thời điểm đó không chứng minh là do tin.</p>
      </div>
      <h3>Tin liên quan trong khoảng này</h3>
      {!news.length && <p className="muted">Không có tin liên quan nào được đăng trong khoảng này.</p>}
      <ul className="news-list">
        {news.slice(0, LISTED_NEWS).map((a) => (
          <li key={a.source_id + a.item_id}>
            <span className="muted">{fmt(a.published_at)}</span>{' '}
            {safeUrl(a.url) ? <a href={a.url} target="_blank" rel="noopener noreferrer">{a.title}</a> : a.title}
          </li>
        ))}
      </ul>
      {news.length > LISTED_NEWS && <p className="muted">Còn {news.length - LISTED_NEWS} tin cũ hơn, xem ở màn hình Tin tức.</p>}
    </>
  )
}
