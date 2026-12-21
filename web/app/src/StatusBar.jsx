import { fmt, Badge, GROUPS } from './ui.jsx'

const STAGES = {
  price: ['Giá', {
    ok: ['good', 'đang cập nhật'],
    problem: ['warn', 'lần lấy gần nhất bị lỗi hoặc thiếu nến'],
    stale: ['warn', 'hơn 10 phút chưa kiểm tra'],
    no_data: ['plain', 'chưa có lần kiểm tra'],
  }],
  news: ['Tin', {
    ok: ['good', 'sẵn sàng cho dự báo'],
    waiting: ['warn', 'chưa sẵn sàng (waiting_news)'],
    no_data: ['plain', 'chưa đọc nguồn nào'],
  }],
  forecast: ['Dự báo', {
    ok: ['good', 'mới'],
    stale: ['warn', 'đã cũ'],
    no_data: ['plain', 'chưa có'],
  }],
}

export default function StatusBar({ source }) {
  const { data, error, at } = source || {}
  if (!data) return <p className="muted">{error ? 'Chưa đọc được trạng thái hệ thống.' : 'Đang đọc trạng thái hệ thống…'}</p>
  // Khi đọc lỗi, trạng thái cũ không còn đáng tin: bỏ màu xanh và ghi rõ giờ đọc.
  return (
    <>
    {error && <p className="notice" role="alert">{error}. Trạng thái bên dưới là của lần đọc lúc {fmt(at)}.</p>}
    <ul className="status" aria-label="Trạng thái hệ thống theo dữ liệu đã lưu">
      {Object.entries(STAGES).map(([key, [name, states]]) => {
        const stage = data[key]
        const [tone, text] = states[stage.status] || ['plain', stage.status]
        const missing = Object.entries(stage.groups || {})
          .filter(([, status]) => status === 'unavailable').map(([group]) => GROUPS[group] || group)
        return (
          <li key={key}>
            <Badge tone={error ? 'plain' : tone}>{name}: {text}</Badge>
            <span className="muted">
              {stage.at ? ' ' + fmt(stage.at) : ''}
              {missing.length ? ' · thiếu nhóm ' + missing.join(', ') : ''}
            </span>
          </li>
        )
      })}
    </ul>
    </>
  )
}
