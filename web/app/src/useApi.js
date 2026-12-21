import { useCallback, useEffect, useRef, useState } from 'react'

async function getJson(url) {
  const response = await fetch(url, { cache: 'no-store', signal: AbortSignal.timeout(10000) })
  if (!response.ok) throw new Error('API trả mã ' + response.status)
  return response.json()
}

const describe = (e) =>
  (e instanceof TypeError || e.name === 'TimeoutError' ? 'Không kết nối được API' : e.message)

// Mỗi khóa có trạng thái riêng; khi lỗi vẫn giữ dữ liệu của lần đọc trước, trừ khi URL đã đổi.
export function useApi(urls, autoRefresh, seconds) {
  const [state, setState] = useState({})
  const [loading, setLoading] = useState(false)
  const latest = useRef(urls)
  const pending = useRef(new Set())

  const load = useCallback(async (key) => {
    const url = latest.current[key]
    if (!url || pending.current.has(url)) return
    pending.current.add(url)
    setLoading(true)
    let next
    try {
      next = { data: await getJson(url), error: null, at: new Date(), url }
    } catch (e) {
      next = { error: describe(e), url }
    }
    pending.current.delete(url)
    setLoading(pending.current.size > 0)
    if (latest.current[key] !== url) return // câu trả lời của bộ lọc cũ
    setState((old) => ({
      ...old,
      [key]: next.error && old[key]?.url === url ? { ...old[key], error: next.error } : next,
    }))
  }, [])

  const refresh = useCallback(() => Object.keys(latest.current).forEach(load), [load])

  useEffect(() => {
    const previous = latest.current
    latest.current = urls
    Object.keys(urls).filter((key) => previous[key] !== urls[key]).forEach(load)
  }, [urls, load])
  useEffect(() => { refresh() }, [refresh])
  useEffect(() => {
    if (!autoRefresh) return undefined
    const timer = setInterval(() => { if (!document.hidden) refresh() }, seconds * 1000)
    return () => clearInterval(timer)
  }, [autoRefresh, seconds, refresh])

  // Không trả dữ liệu của URL cũ cho bộ lọc mới.
  const current = Object.fromEntries(Object.entries(state).filter(([key, v]) => v.url === urls[key]))
  return { state: current, loading, refresh }
}
