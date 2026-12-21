import { useEffect, useState } from 'react'
import { fmt, getSource, safeUrl, Badge, GROUPS, Panel } from './ui.jsx'

// Bản ghi dự báo không đổi, nên chỉ đọc lại khi đổi kỳ hoặc khi người dùng thử lại.
function useEvidence(forecastId) {
  const [result, setResult] = useState({})
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const url = '/api/forecasts/news?forecast_id=' + encodeURIComponent(forecastId)
    fetch(url, { cache: 'no-store', signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]) })
      .then((response) => {
        if (!response.ok) throw new Error('API trả mã ' + response.status)
        return response.json()
      })
      .then((data) => setResult({ forecastId, data }))
      .catch((e) => {
        if (controller.signal.aborted) return
        setResult({ forecastId, error: e instanceof TypeError || e.name === 'TimeoutError' ? 'Không kết nối được API' : e.message })
      })
    return () => controller.abort()
  }, [forecastId, attempt])
  const source = result.forecastId === forecastId ? result : {}
  return [source, () => { setResult({}); setAttempt((n) => n + 1) }]
}

const STATUS = {
  recent_events: 'có tin trong 60 phút trước dự báo',
  no_new_events: 'không có tin mới trong 60 phút',
  unavailable: 'nguồn không sẵn sàng',
}

export default function Evidence({ forecast, id, title, actions }) {
  const [source, retry] = useEvidence(forecast.forecast_id)
  return (
    <Panel id={id} title={title} source={source}
      actions={<div className="actions">{source.error && <button onClick={retry}>Thử lại</button>}{actions}</div>}>
      {(data) => (!data.news_cutoff_at ? (
        <p>Dự báo này không có bản ghi tin tức (ví dụ được tạo bằng lệnh replay), nên không xác định được căn cứ.</p>
      ) : (
        <>
          <p className="muted">
            Tin đã xét đến lúc {fmt(data.news_cutoff_at)}.{' '}
            {Object.entries(data.source_status).map(([group, status]) =>
              (GROUPS[group] || group) + ': ' + (STATUS[status] || status)).join('; ')}
          </p>
          {!data.items.length && !data.missing && <p>Không có tin liên quan trong 24 giờ trước dự báo này. Mô hình chỉ dựa vào dữ liệu giá và việc không có tin.</p>}
          {data.items.map((a) => (
            <article className="item" key={a.url + a.published_at}>
              <div><Badge>{GROUPS[a.category] || a.category || '—'}</Badge></div>
              <strong>{a.title}</strong>
              {a.summary && <p className="summary">{a.summary}</p>}
              <div className="muted">{getSource(a.source_id)} · đăng {fmt(a.published_at)}</div>
              {safeUrl(a.url) && <a href={a.url} target="_blank" rel="noopener noreferrer">Mở bài gốc</a>}
            </article>
          ))}
          {data.missing > 0 && <p className="muted">{data.missing} bài đã ghi nhận không còn trong cơ sở dữ liệu.</p>}
        </>
      ))}
    </Panel>
  )
}
