import { useMemo, useState } from 'react'
import { hhmm } from './ui.jsx'
import { useApi } from './useApi.js'
import Overview from './Overview.jsx'
import News from './News.jsx'
import History from './History.jsx'
import PriceChart from './PriceChart.jsx'
import StatusBar from './StatusBar.jsx'

const rangeQuery = (range) => (range === 'recent' ? 'limit=50' : 'hours=' + range)
const VIEWS = { overview: ['Tổng quan', Overview], chart: ['Biểu đồ', PriceChart], news: ['Tin tức & nguồn', News], history: ['Lịch sử', History] }

export default function App() {
  const [view, setView] = useState('overview')
  const [auto, setAuto] = useState(true)
  const [seconds, setSeconds] = useState(60)
  const [range, setRange] = useState('recent')
  const [barInterval, setBarInterval] = useState('5m')
  const urls = useMemo(() => ({
    // Nến chỉ được tải khi đang mở màn hình biểu đồ.
    ...(view === 'chart' && { candles: '/api/market/candles?interval=' + barInterval }),
    status: '/api/status',
    latest: '/api/forecasts/latest',
    history: '/api/forecasts/history?' + rangeQuery(range),
    news: '/api/news?limit=50',
    sources: '/api/sources/health',
    checks: '/api/market/checks?limit=100',
  }), [range, view, barInterval])
  const { state, loading, refresh } = useApi(urls, auto, seconds)
  const View = VIEWS[view][1]
  const parts = Object.values(state)
  const failed = parts.filter((p) => p.error).length
  const updated = parts.map((p) => p.at).filter(Boolean).sort((a, b) => b - a)[0]

  return (
    <>
      <header><div className="wrap"><h1>Gold Market Forecast</h1><div className="muted">PAXG/USDT · thông tin từ bản ghi đã lưu</div></div></header>
      <main className="wrap">
        <div className="toolbar">
          <nav aria-label="Màn hình">
            {Object.entries(VIEWS).map(([id, [label]]) => (
              <button key={id} aria-current={view === id ? 'page' : undefined} onClick={() => setView(id)}>{label}</button>
            ))}
          </nav>
          <div className="actions">
            <label className="check"><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> Tự làm mới</label>
            <select aria-label="Chu kỳ làm mới" value={seconds} disabled={!auto} onChange={(e) => setSeconds(Number(e.target.value))}>
              <option value={30}>30 giây</option><option value={60}>1 phút</option><option value={300}>5 phút</option>
            </select>
            <button onClick={refresh} aria-disabled={loading}>{loading ? 'Đang tải…' : 'Làm mới'}</button>
          </div>
        </div>
        <p className={failed ? 'notice' : 'muted'}>
          {failed ? failed + '/' + Object.keys(urls).length + ' phần dữ liệu đang lỗi. ' : ''}
          {updated ? 'Đọc thành công lúc ' + hhmm(updated) : 'Chưa đọc được dữ liệu.'}
        </p>
        <StatusBar source={state.status} />
        <View state={state} barInterval={barInterval} setBarInterval={setBarInterval} range={range} setRange={setRange} exportUrl={'/api/forecasts/export.csv?' + rangeQuery(range)} />
      </main>
    </>
  )
}
