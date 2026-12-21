import { useState } from 'react'
import { fmt, getSource, safeUrl, Panel, Badge, GROUPS } from './ui.jsx'

const STATUS = {
  active_with_items: ['good', 'Có bài mới'],
  active_no_new_items: ['good', 'Hoạt động, không có bài mới'],
  stale: ['warn', 'Dữ liệu cũ'],
  error: ['bad', 'Lỗi lần kiểm tra gần nhất'],
}

const relevance = (a) =>
  a.relevant === 1 ? 'Liên quan' : a.review_required ? 'Cần xem lại' : a.relevant === 0 ? 'Không liên quan' : 'Chờ phân loại'
const key = (a) => [a.source_id, a.item_id, a.version].join('|')

function Article({ a, fallback }) {
  return (
    <article className="item">
      <div>
        <Badge>{GROUPS[a.source_group] || a.source_group}</Badge> <Badge>{relevance(a)}</Badge>{' '}
        {fallback && <Badge tone="warn">Bài cũ · hiển thị dự phòng, không dùng cho dự báo</Badge>}
      </div>
      <strong>{a.title}</strong>
      <div className="muted">
        {getSource(a.source_id)} · đăng {fmt(a.published_at)} · nhận {fmt(a.received_at)} ·{' '}
        {a.processed_at ? 'phân loại ' + fmt(a.processed_at) : 'chưa phân loại'}
      </div>
      {safeUrl(a.url) && <a href={a.url} target="_blank" rel="noopener noreferrer">Mở bài gốc</a>}
    </article>
  )
}

export default function News({ state }) {
  const [group, setGroup] = useState('all')
  const inGroup = (a) => group === 'all' || a.source_group === group
  return (
    <div className="grid">
      <Panel title="Bài đã lưu" source={state.news} emptyText="Chưa có bài nào được lưu."
        isEmpty={(d) => !d.items.length && !d.fallback?.length}
        actions={
          <select aria-label="Lọc nhóm tin" value={group} onChange={(e) => setGroup(e.target.value)}>
            <option value="all">Tất cả</option><option value="economy">Kinh tế</option><option value="politics">Chính trị</option>
          </select>
        }>
        {(data) => {
          const fallback = (data.fallback || []).filter(inGroup)
          const used = new Set(fallback.map(key))
          const rest = data.items.filter((a) => inGroup(a) && !used.has(key(a)))
          if (!fallback.length && !rest.length) return <p className="muted">Không có bài trong nhóm này.</p>
          return (
            <>
              {fallback.map((a) => <Article key={key(a)} a={a} fallback />)}
              {rest.map((a) => <Article key={key(a)} a={a} />)}
            </>
          )
        }}
      </Panel>
      <Panel title="Trạng thái nguồn" source={state.sources} isEmpty={(d) => !d.sources.length} emptyText="Chưa có nguồn nào.">
        {(data) => data.sources.map((s) => {
          const [tone, text] = STATUS[s.status] || ['plain', 'Chưa kiểm tra']
          return (
            <div className="item" key={s.source_id}>
              <strong>{getSource(s.source_id)}</strong>
              <div><Badge tone={tone}>{text}</Badge></div>
              <div className="muted">Thành công gần nhất: {fmt(s.last_success_at)}</div>
            </div>
          )
        })}
      </Panel>
    </div>
  )
}
