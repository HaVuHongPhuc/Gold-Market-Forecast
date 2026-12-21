import { useEffect, useState } from 'react'

const dateTime = new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', dateStyle: 'short', timeStyle: 'medium' })
const clock = new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', timeStyle: 'short' })
const number = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 })

export const fmt = (value) => (value ? dateTime.format(new Date(value)) : '—')
export const hhmm = (value) => clock.format(new Date(value))
export const price = (value) => (value == null ? '—' : number.format(Number(value)))
export const percent = (value, digits = 1) => (Number(value) * 100).toFixed(digits).replace('.', ',') + '%'

// Cập nhật theo giờ để nhãn "quá giờ đích" đúng cả khi tắt tự làm mới.
export function useNow(ms = 15000) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), ms)
    return () => clearInterval(timer)
  }, [ms])
  return now
}

export const GROUPS = { economy: 'Kinh tế', politics: 'Chính trị' }
const SOURCES = {
  fed_monetary: 'Fed · chính sách tiền tệ',
  bls_cpi: 'BLS · CPI',
  bls_employment: 'BLS · việc làm',
  eu_council: 'Hội đồng EU',
}
export const getSource = (id) => SOURCES[id] || id
export const safeUrl = (url) => (/^https?:\/\//i.test(url) ? url : undefined)

export const Badge = ({ tone = 'plain', children }) => <span className={'badge ' + tone}>{children}</span>

export function Result({ forecast }) {
  const now = useNow()
  if (forecast.label == null) {
    const late = now > new Date(forecast.target_at).getTime()
    return <Badge tone="warn">{late ? 'Quá giờ đích, chưa chấm' : 'Chờ giá đích'}</Badge>
  }
  return <Badge tone={forecast.label ? 'good' : 'bad'}>{forecast.label ? 'Tăng' : 'Không tăng'}</Badge>
}

export const Scroll = ({ label, children }) => (
  <div className="scroll" role="region" aria-label={label} tabIndex={0}>{children}</div>
)

// Khối dữ liệu: đang tải, lỗi (kèm dữ liệu cũ), chưa có dữ liệu.
export function Panel({ id, title, source, isEmpty, emptyText, children, actions }) {
  const { data, error, at } = source || {}
  return (
    <section className="card" id={id} tabIndex={id ? -1 : undefined}>
      <div className="card-head"><h2>{title}</h2>{actions}</div>
      {error && (
        <p className="notice" role="alert">
          {error}. {data ? 'Đang hiển thị dữ liệu đọc lúc ' + hhmm(at) + '.' : 'Kiểm tra server dashboard rồi bấm Làm mới.'}
        </p>
      )}
      {!data && !error && <div className="skeleton" role="status" aria-label="Đang tải" />}
      {data && (isEmpty?.(data) ? <p className="muted">{emptyText}</p> : children(data))}
    </section>
  )
}
