import { useNow } from './ui.jsx'

const CANDLE = 5 * 60 * 1000

const remaining = (ms) => {
  const total = Math.max(0, Math.ceil(ms / 1000))
  return String(Math.floor(total / 60)).padStart(2, '0') + ':' + String(total % 60).padStart(2, '0')
}

// Tách riêng để mỗi giây chỉ render lại phần đồng hồ.
export default function Countdown({ target }) {
  const now = useNow(1000)
  const left = new Date(target).getTime() - now
  return (
    <dl className="countdown">
      <div>
        <dt>{left > 0 ? 'Còn lại đến giờ đích' : 'Đã qua giờ đích'}</dt>
        <dd>{left > 0 ? remaining(left) : '00:00'}</dd>
      </div>
      <div>
        <dt>Nến 5 phút kế đóng sau</dt>
        <dd>{remaining(CANDLE - (now % CANDLE))}</dd>
      </div>
    </dl>
  )
}
