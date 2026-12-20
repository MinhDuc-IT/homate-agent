import { useCallback, useEffect, useState } from 'react'
import { apiFetch, readJson } from '@/api/http'
import { API_DASHBOARD } from '@/config/api'
import { type Activity, activityText, sourceLabel } from '@/api/operations'

export function ActivityPanel() {
  const [items,setItems] = useState<Activity[]>([])
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(true)
  const [more,setMore] = useState(false)
  const load = useCallback(async (before?:string) => { setBusy(true); try {const rows = await readJson<Activity[]>(await apiFetch(`${API_DASHBOARD}/activity${before ? `?before=${encodeURIComponent(before)}` : ''}`)); setItems(old => before ? [...old,...rows] : rows); setMore(rows.length === 50); setError('') } catch {setError('Không tải được lịch sử.')} finally {setBusy(false)} },[])
  useEffect(() => {
    let alive=true
    void apiFetch(`${API_DASHBOARD}/activity`).then(readJson<Activity[]>).then(rows=>{if(alive){setItems(rows);setMore(rows.length===50);setBusy(false)}}).catch(()=>{if(alive){setError('Không tải được lịch sử.');setBusy(false)}})
    const update=()=>{void load()};window.addEventListener('operations.changed',update)
    return()=>{alive=false;window.removeEventListener('operations.changed',update)}
  },[load])
  return <section className="space-y-3 rounded-2xl border bg-white p-4 text-sm"><h2 className="font-bold">Lịch sử hoạt động</h2><p className="text-gray-600">Ghi nhận thực thi từ khi bật chức năng này. Đề xuất chưa thực hiện không được tính là thành công.</p>
    <button onClick={() => void load()} disabled={busy} className="rounded-lg border px-3 py-2">{busy ? 'Đang tải…' : 'Tải lại'}</button>
    {error && <p role="alert">{error}</p>}{!busy && !error && !items.length && <p>Chưa có hoạt động.</p>}
    <ol className="space-y-2">{items.map(item => <li key={item.id} className="rounded-xl border p-3"><p className="font-semibold">{item.subject}</p><p>{activityText(item)}</p><p className="text-xs text-gray-500">{new Date(item.created_at).toLocaleString('vi-VN')} · {item.actor_name || 'Hệ thống'} · {sourceLabel[item.source] || item.source}</p></li>)}</ol>
    {more && <button disabled={busy} onClick={() => void load(items.at(-1)?.created_at)} className="rounded-lg border p-2">Xem cũ hơn</button>}
  </section>
}
