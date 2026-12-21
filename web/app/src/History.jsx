import { useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import Charts from './Charts.jsx'
import Evidence from './Evidence.jsx'
import { fmt, percent, price, Panel, Result, Badge, Scroll } from './ui.jsx'

const CHECK = {
  ok: ['good', 'Đủ nến'],
  missing_expected_candle: ['warn', 'Thiếu nến kỳ này'],
  error: ['bad', 'Lỗi lấy giá'],
}
const time = (value) => new Date(value).getTime()
const RANGES = [['recent', '50 gần nhất'], ['1', '1 giờ'], ['24', '24 giờ'], ['168', '7 ngày']]
const PAGE = 50

function ForecastTable({ items, onEvidence, onLog }) {
  const [page, setPage] = useState(0)
  const pages = Math.ceil(items.length / PAGE)
  const current = Math.min(page, pages - 1)
  return (
    <>
      <Scroll label="Bảng dự báo cũ">
        <table>
          <thead><tr>{['Giờ gốc', 'Giờ đích', 'Xác suất tăng', 'Kết quả', 'Giá gốc', 'Giá đích', 'Chi tiết'].map((x) => <th key={x}>{x}</th>)}</tr></thead>
          <tbody>
            {items.slice(current * PAGE, (current + 1) * PAGE).map((f) => (
              <tr key={f.forecast_id}>
                <td>{fmt(f.base_at)}</td><td>{fmt(f.target_at)}</td><td>{percent(f.prob_up)}</td>
                <td><Result forecast={f} /></td><td>{price(f.base_close)}</td><td>{price(f.target_close)}</td>
                <td className="row-actions">
                  <button aria-label={'Căn cứ tin của kỳ ' + fmt(f.base_at)} onClick={() => onEvidence(f)}>Căn cứ</button>
                  <button aria-label={'Log Binance của kỳ ' + fmt(f.base_at)} onClick={() => onLog(f.base_at)}>Log giá</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Scroll>
      {pages > 1 && (
        <div className="actions pager">
          <button aria-disabled={current === 0} onClick={() => setPage(Math.max(0, current - 1))}>Mới hơn</button>
          <span className="muted">Trang {current + 1}/{pages}</span>
          <button aria-disabled={current === pages - 1} onClick={() => setPage(Math.min(pages - 1, current + 1))}>Cũ hơn</button>
        </div>
      )}
    </>
  )
}

function ChecksTable({ rows }) {
  return (
    <Scroll label="Bảng kiểm tra giá Binance">
      <table>
        <thead><tr>{['Kỳ gốc', 'Kiểm tra lúc', 'Trạng thái', 'Nến đóng gần nhất', 'Tuổi nến', 'Độ trễ REST'].map((x) => <th key={x}>{x}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => {
            const [tone, text] = CHECK[r.status] || ['plain', r.status]
            return (
              <tr key={r.check_id ?? i}>
                <td>{fmt(r.base_at)}</td><td>{fmt(r.checked_at)}</td>
                <td><Badge tone={tone}>{text}</Badge>{r.error && ' ' + r.error}</td>
                <td>{fmt(r.latest_closed_at)}</td>
                <td>{r.candle_age_seconds == null ? '—' : Math.round(r.candle_age_seconds) + ' giây'}</td>
                <td>{r.request_latency_seconds == null ? '—' : Number(r.request_latency_seconds).toFixed(3) + ' giây'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </Scroll>
  )
}

export default function History({ state, range, setRange, exportUrl }) {
  const [period, setPeriod] = useState(null)
  const [selected, setSelected] = useState(null)
  const [onlyProblems, setOnlyProblems] = useState(false)
  const opener = useRef(null)
  // Đóng khối căn cứ thì trả focus về nút đã mở nó.
  const closeEvidence = () => {
    flushSync(() => setSelected(null))
    opener.current?.focus()
  }
  // Cập nhật màn hình rồi focus tới khối vừa mở, để người dùng thấy kết quả của nút bấm.
  const reveal = (id, update) => {
    flushSync(update)
    const block = document.getElementById(id)
    block.scrollIntoView()
    block.focus({ preventScroll: true })
  }
  const empty = range === 'recent' ? 'Chưa có dự báo nào.' : 'Không có dự báo trong khoảng thời gian này.'
  return (
    <>
      <div className="filters">
        <div className="actions" role="group" aria-label="Khoảng thời gian">
          {RANGES.map(([value, label]) => (
            <button key={value} aria-pressed={range === value} onClick={() => setRange(value)}>{label}</button>
          ))}
        </div>
        <a className="button" href={exportUrl} download="forecasts.csv">Tải CSV</a>
      </div>
      <Panel title="Biểu đồ" source={state.history} isEmpty={(d) => !d.items.length} emptyText={empty}>
        {(data) => <Charts key={range} items={data.items} news={data.news} />}
      </Panel>
      <Panel title="Dự báo cũ" source={state.history} isEmpty={(d) => !d.items.length} emptyText={empty}>
        {(data) => (
          <ForecastTable key={range} items={data.items}
            onEvidence={(f) => {
              opener.current = document.activeElement
              reveal('evidence', () => setSelected(f))
            }}
            onLog={(baseAt) => reveal('checks', () => setPeriod(baseAt))} />
        )}
      </Panel>
      {selected && (
        <Evidence id="evidence" forecast={selected} title={'Căn cứ tin · kỳ ' + fmt(selected.base_at)}
          actions={<button onClick={closeEvidence}>Đóng</button>} />
      )}
      <Panel id="checks" title={period ? 'Kiểm tra giá Binance · kỳ ' + fmt(period) : 'Kiểm tra giá Binance theo kỳ'} source={state.checks}
        isEmpty={(d) => !d.items.length} emptyText="Chưa có lần kiểm tra giá live nào."
        actions={
          <div className="actions">
            <label className="check"><input type="checkbox" checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} /> Chỉ kỳ có vấn đề</label>
            {period && <button onClick={() => setPeriod(null)}>Tất cả các kỳ</button>}
          </div>
        }>
        {(data) => {
          const rows = data.items.filter((r) =>
            (!period || time(r.base_at) === time(period)) && (!onlyProblems || r.status !== 'ok'))
          return rows.length ? <ChecksTable rows={rows} /> : <p className="muted">Không có bản ghi phù hợp trong 100 lần kiểm tra gần nhất.</p>
        }}
      </Panel>
    </>
  )
}
