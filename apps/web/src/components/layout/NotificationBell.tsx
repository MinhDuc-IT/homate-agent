import { useCallback, useEffect, useState } from 'react'
import { BellIcon } from '@/assets/icons/HomemateIcons'
import { apiFetch, readJson } from '@/api/http'
import { API_DASHBOARD } from '@/config/api'
import { type Activity, activityText } from '@/api/operations'

export function NotificationBell() {
  const [open,setOpen] = useState(false)
  const [data,setData] = useState<{items:Activity[];unread:number}>({items:[],unread:0})
  const [error,setError] = useState('')
  const load = useCallback(async () => {try {setData(await readJson(await apiFetch(`${API_DASHBOARD}/notifications`))); setError('')} catch {setError('Không tải được thông báo.')}},[])
  useEffect(() => {
    let alive=true
    void apiFetch(`${API_DASHBOARD}/notifications`).then(readJson<{items:Activity[];unread:number}>).then(value=>{if(alive)setData(value)}).catch(()=>{if(alive)setError('Không tải được thông báo.')})
    const update=()=>{void load()};window.addEventListener('operations.changed',update);const timer=window.setInterval(update,30000)
    return()=>{alive=false;window.removeEventListener('operations.changed',update);window.clearInterval(timer)}
  },[load])
  async function read(id?:string) {try {await readJson(await apiFetch(`${API_DASHBOARD}/notifications/${id ? `${id}/read` : 'read'}`,{method:'POST'})); await load()} catch {setError('Không đánh dấu đã đọc được.')}}
  return <div className="relative">
    <button type="button" aria-label="Thông báo" aria-expanded={open} onClick={()=>{setOpen(!open);void load()}} className="flex h-9 w-9 items-center justify-center rounded-full border bg-white text-[#5A6860]"><BellIcon className="h-4 w-4" /></button>
    {data.unread>0 && <span className="pointer-events-none absolute -right-1 -top-1 rounded-full bg-red-500 px-1 text-xs text-white">{data.unread>99?'99+':data.unread}</span>}
    {open && <section aria-label="Danh sách thông báo" className="absolute right-0 top-12 z-50 max-h-[65vh] w-[min(360px,85vw)] overflow-y-auto rounded-xl border bg-white p-3 text-sm shadow-xl">
      <div className="flex justify-between gap-2"><h2 className="font-bold">Thông báo</h2><button onClick={()=>setOpen(false)} aria-label="Đóng thông báo">Đóng</button></div>
      {error && <p role="alert">{error}</p>}{!data.items.length && !error && <p className="py-4">Chưa có thông báo.</p>}
      {data.unread>0 && <button className="my-2 text-[#1E4D38] underline" onClick={()=>void read()}>Đánh dấu tất cả đã đọc</button>}
      <ul>{data.items.map(item=><li key={item.id} className={`my-2 rounded-lg border p-2 ${item.is_read?'':'bg-green-50'}`}><p className="font-semibold">{item.subject}</p><p>{activityText(item)}</p><time className="text-xs text-gray-500">{new Date(item.created_at).toLocaleString('vi-VN')}</time>{!item.is_read && <button onClick={()=>void read(item.id)} className="ml-2 text-xs underline">Đã đọc</button>}</li>)}</ul>
    </section>}
  </div>
}
