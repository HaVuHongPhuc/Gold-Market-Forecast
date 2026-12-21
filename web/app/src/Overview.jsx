import Countdown from './Countdown.jsx'
import Evidence from './Evidence.jsx'
import { fmt, hhmm, price, percent, useNow, Panel, Result, Badge } from './ui.jsx'

// Cùng quy tắc với tin Discord: so xác suất với 50%.
const lean = (p) => (p > 0.5 ? 'Nghiêng tăng' : p < 0.5 ? 'Nghiêng không tăng' : 'Trung tính')

function Latest({ f }) {
  const now = useNow()
  const p = Number(f.prob_up)
  const expired = now > new Date(f.target_at).getTime()
  return (
    <>
      {expired && <p><Badge tone="warn">Dự báo cũ: đã qua giờ đích</Badge></p>}
      <div className="verdict">
        <div className="prob">{percent(p)}</div>
        <div>
          <p className="lean">{lean(p)}</p>
          <p className="muted">Xác suất giá đóng cửa tăng sau 15 phút</p>
        </div>
      </div>
      <div className="scale" aria-hidden="true">
        <div className="scale-bar">
          <div className="scale-fill" style={{ insetInlineStart: Math.min(p, 0.5) * 100 + '%', inlineSize: Math.abs(p - 0.5) * 100 + '%' }} />
          <div className="scale-mid" />
          <div className="scale-mark" style={{ insetInlineStart: p * 100 + '%' }} />
        </div>
        <div className="scale-ends"><span>0% · không tăng</span><span>50%</span><span>tăng · 100%</span></div>
      </div>
      <Countdown target={f.target_at} />
      <div className="window">
        <div>
          <div className="muted">Giá gốc lúc {hhmm(f.base_at)}</div>
          <div className="price">{price(f.base_close)}</div>
        </div>
        <div>
          <div className="muted">Giá đích lúc {hhmm(f.target_at)}</div>
          <div className="price">{price(f.target_close)}</div>
          <Result forecast={f} />
        </div>
      </div>
      <dl>
        <dt>Giờ gốc</dt><dd>{fmt(f.base_at)}</dd>
        <dt>Giờ đích</dt><dd>{fmt(f.target_at)}</dd>
        <dt>Tạo lúc</dt><dd>{fmt(f.generated_at)}</dd>
        <dt>Mô hình</dt><dd>{f.model_version}</dd>
      </dl>
      <p className="muted">Thông tin tham khảo, không phải lời khuyên đầu tư.</p>
    </>
  )
}

export default function Overview({ state }) {
  const forecast = state.latest?.data?.items[0]
  return (
    <>
      <Panel title="Dự báo mới nhất · PAXG/USDT" source={state.latest} isEmpty={(d) => !d.items.length}
        emptyText="Chưa có dự báo. Hãy chạy tiến trình live; thanh trạng thái phía trên cho biết phần nào còn thiếu.">
        {(data) => <Latest f={data.items[0]} />}
      </Panel>
      {forecast && <Evidence forecast={forecast} title="Căn cứ tin tức của dự báo này" />}
    </>
  )
}
