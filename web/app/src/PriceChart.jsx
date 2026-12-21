import { useEffect, useMemo, useRef, useState } from 'react'
import {
  CandlestickSeries, createChart, createSeriesMarkers, HistogramSeries, LineSeries,
} from 'lightweight-charts'
import { fmt, hhmm, price, percent, Panel, Scroll, safeUrl } from './ui.jsx'

export const INTERVALS = [['5m', '5 phút'], ['15m', '15 phút'], ['1h', '1 giờ'], ['4h', '4 giờ']]
const SECONDS = { '5m': 300, '15m': 900, '1h': 3600, '4h': 14400 }
const AVERAGES = [[7, '--ma7'], [25, '--ma25'], [99, '--ma99']]
// Khung lớn hơn gom quá nhiều dự báo vào một nến nên không đánh dấu.
const MARKED = ['5m', '15m']

const day = new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', day: '2-digit', month: '2-digit' })
const volume = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 3 })

function movingAverage(bars, length) {
  let sum = 0
  return bars.flatMap((bar, i) => {
    sum += bar.close
    if (i >= length) sum -= bars[i - length].close
    return i >= length - 1 ? [{ time: bar.time, value: sum / length }] : []
  })
}

// Mỗi nến chỉ giữ dự báo mới nhất và một dấu tin, để biểu đồ không rối.
function buildMarkers(data, interval, color) {
  const seconds = SECONDS[interval]
  const known = new Set(data.bars.map((b) => b.time))
  const bucket = (ms) => Math.floor(ms / 1000 / seconds) * seconds
  const markers = new Map()
  if (MARKED.includes(interval)) {
    for (const f of data.forecasts) { // mới nhất đứng trước
      const time = bucket(Date.parse(f.base_at) - 1) // nến đóng tại giờ gốc
      if (!known.has(time) || markers.has('f' + time)) continue
      const up = Number(f.prob_up) > 0.5
      const right = f.label == null ? null : up === Boolean(f.label)
      markers.set('f' + time, {
        time, position: up ? 'belowBar' : 'aboveBar', shape: up ? 'arrowUp' : 'arrowDown',
        color: color(right == null ? '--muted' : right ? '--up' : '--down'),
      })
    }
  }
  for (const a of data.news) {
    const time = bucket(Date.parse(a.published_at))
    if (known.has(time)) markers.set('n' + time, { time, position: 'aboveBar', shape: 'circle', color: color('--gold'), text: 'Tin' })
  }
  return [...markers.values()].sort((a, b) => a.time - b.time)
}

function Canvas({ data, interval, showMarks, onHover }) {
  const holder = useRef(null)
  const api = useRef(null)
  const [theme, setTheme] = useState(0)

  useEffect(() => {
    const query = window.matchMedia('(prefers-color-scheme: dark)')
    const changed = () => setTheme((n) => n + 1)
    query.addEventListener('change', changed)
    return () => query.removeEventListener('change', changed)
  }, [])

  useEffect(() => {
    const chart = createChart(holder.current, {
      autoSize: true,
      localization: { locale: 'vi-VN', timeFormatter: (t) => fmt(t * 1000), priceFormatter: price },
      timeScale: {
        timeVisible: true,
        tickMarkFormatter: (t, type) => (type < 3 ? day.format(t * 1000) : hhmm(t * 1000)),
      },
    })
    const candles = chart.addSeries(CandlestickSeries, { borderVisible: false })
    const volumes = chart.addSeries(HistogramSeries, { priceFormat: { type: 'volume' }, priceLineVisible: false }, 1)
    const averages = AVERAGES.map(() => chart.addSeries(LineSeries, {
      lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
    }))
    chart.panes()[1].setStretchFactor(0.3)
    api.current = { chart, candles, volumes, averages, markers: createSeriesMarkers(candles, []), fitted: false }
    return () => chart.remove()
  }, [])

  useEffect(() => {
    const { chart, candles, volumes, averages, markers } = api.current
    const styles = getComputedStyle(holder.current)
    const color = (name) => styles.getPropertyValue(name).trim()
    chart.applyOptions({
      layout: { background: { color: color('--surface') }, textColor: color('--muted'), panes: { separatorColor: color('--line') } },
      grid: { vertLines: { color: color('--line') }, horzLines: { color: color('--line') } },
    })
    candles.applyOptions({
      upColor: color('--up'), downColor: color('--down'), wickUpColor: color('--up'), wickDownColor: color('--down'),
    })
    candles.setData(data.bars)
    volumes.setData(data.bars.map((b) => ({
      time: b.time, value: b.volume, color: color(b.close >= b.open ? '--up' : '--down'),
    })))
    AVERAGES.forEach(([length, token], i) => {
      averages[i].applyOptions({ color: color(token) })
      averages[i].setData(movingAverage(data.bars, length))
    })
    markers.setMarkers(showMarks ? buildMarkers(data, interval, color) : [])
    // Chỉ đặt khung nhìn lần đầu, để làm mới không làm mất vị trí đang xem.
    if (!api.current.fitted) {
      const size = data.bars.length
      chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, size - 150), to: size + 2 })
      api.current.fitted = true
    }
  }, [data, interval, showMarks, theme])

  useEffect(() => {
    const { chart } = api.current
    const move = (event) => onHover(event.time ?? null)
    chart.subscribeCrosshairMove(move)
    return () => chart.unsubscribeCrosshairMove(move)
  }, [onHover])

  return <div ref={holder} className="price-chart" role="img" aria-label="Biểu đồ nến PAXG/USDT. Số liệu gần nhất có ở bảng bên dưới." />
}

function Readout({ bars, time }) {
  const index = useMemo(() => new Map(bars.map((b, i) => [b.time, i])), [bars])
  const at = index.get(time) ?? bars.length - 1
  const bar = bars[at]
  const averages = useMemo(
    () => AVERAGES.map(([length]) => [length, new Map(movingAverage(bars, length).map((p) => [p.time, p.value]))]),
    [bars])
  const change = (bar.close - bar.open) / bar.open
  return (
    <div className="readout">
      <div>
        <strong>{fmt(bar.time * 1000)}</strong> · Mở {price(bar.open)} · Cao {price(bar.high)} · Thấp {price(bar.low)} ·
        Đóng {price(bar.close)} · <span className={change >= 0 ? 'up-text' : 'down-text'}>{change > 0 ? '+' : ''}{percent(change, 2)}</span> ·
        Biên độ {percent((bar.high - bar.low) / bar.low, 2)} · KL {volume.format(bar.volume)} PAXG
        {!bar.complete && ' · nến chưa đủ dữ liệu'}
      </div>
      <div className="legend">
        {averages.map(([length, values]) => (
          <span key={length}><i className={'ma' + length} />MA({length}) {values.has(bar.time) ? price(values.get(bar.time)) : '—'}</span>
        ))}
      </div>
    </div>
  )
}

function Body({ data, interval }) {
  const [time, setTime] = useState(null)
  const [showMarks, setShowMarks] = useState(true)
  const recent = data.bars.slice(-20).reverse()
  return (
    <>
      <Readout bars={data.bars} time={time} />
      <Canvas key={interval} data={data} interval={interval} showMarks={showMarks} onHover={setTime} />
      <label className="check"><input type="checkbox" checked={showMarks} onChange={(e) => setShowMarks(e.target.checked)} /> Hiện dấu dự báo và tin</label>
      <p className="muted">
        Mũi tên: hướng mô hình nghiêng về{MARKED.includes(interval) ? '' : ' (chỉ hiện ở khung 5 và 15 phút)'}; xanh là đúng,
        đỏ là sai, xám là chờ chấm. Chấm vàng: có tin liên quan. Chỉ gồm nến đã đóng và đã lưu; giờ Việt Nam.
      </p>
      {data.news.length > 0 && (
        <ul className="news-list">
          {data.news.slice(0, 5).map((a) => (
            <li key={a.source_id + a.item_id}>
              <span className="muted">{fmt(a.published_at)}</span>{' '}
              {safeUrl(a.url) ? <a href={a.url} target="_blank" rel="noopener noreferrer">{a.title}</a> : a.title}
            </li>
          ))}
        </ul>
      )}
      <details>
        <summary>Bảng 20 nến gần nhất</summary>
        <Scroll label="Bảng nến gần nhất">
          <table>
            <thead><tr>{['Giờ mở', 'Mở', 'Cao', 'Thấp', 'Đóng', 'Khối lượng'].map((x) => <th key={x}>{x}</th>)}</tr></thead>
            <tbody>
              {recent.map((b) => (
                <tr key={b.time}>
                  <td>{fmt(b.time * 1000)}</td><td>{price(b.open)}</td><td>{price(b.high)}</td>
                  <td>{price(b.low)}</td><td>{price(b.close)}</td><td>{volume.format(b.volume)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Scroll>
      </details>
    </>
  )
}

export default function PriceChart({ state, barInterval, setBarInterval }) {
  return (
    <Panel title="PAXG/USDT · giá đã lưu" source={state.candles} isEmpty={(d) => !d.bars.length}
      emptyText="Chưa lưu nến nào. Hãy chạy tiến trình live."
      actions={
        <div className="actions" role="group" aria-label="Khung thời gian của nến">
          {INTERVALS.map(([value, label]) => (
            <button key={value} aria-pressed={barInterval === value} onClick={() => setBarInterval(value)}>{label}</button>
          ))}
        </div>
      }>
      {(data) => <Body data={data} interval={data.interval} />}
    </Panel>
  )
}
