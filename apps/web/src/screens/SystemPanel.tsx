import { useCallback, useEffect, useState } from 'react'
import { apiFetch, readJson } from '@/api/http'
import { API_DASHBOARD } from '@/config/api'

type System = {services:{name:string;status:string;details:string}[];speech:{provider:string;key_configured:boolean};note:string}
export function SystemPanel() {
  const [data,setData] = useState<System | null>(null)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(true)
  const load = useCallback(async () => { setBusy(true); try { setData(await readJson<System>(await apiFetch(`${API_DASHBOARD}/system`))); setError('') } catch { setError('Không kiểm tra được trạng thái dịch vụ.') } finally {setBusy(false)} },[])
  useEffect(() => {
    let alive=true
    void apiFetch(`${API_DASHBOARD}/system`).then(readJson<System>).then(value=>{if(alive){setData(value);setBusy(false)}}).catch(()=>{if(alive){setError('Không kiểm tra được trạng thái dịch vụ.');setBusy(false)}})
    return()=>{alive=false}
  },[])
  return <section className="space-y-3 rounded-2xl border bg-white p-4 text-sm">
    <div className="flex items-center justify-between"><h2 className="font-bold">Trạng thái hệ thống</h2><button disabled={busy} onClick={() => void load()} className="rounded-lg border px-3 py-2">{busy ? 'Đang kiểm tra…' : 'Kiểm tra lại'}</button></div>
    {error && <p role="alert">{error}</p>}
    {data?.services.map(service => <div key={service.name} className="rounded-lg bg-slate-50 p-3"><p className="font-semibold">{service.name} · {service.status === 'reachable' ? 'Đã kết nối' : 'Chưa kết nối'}</p><p className="text-gray-600">{service.details}</p></div>)}
    {data && <><p>TTS của nhà: {data.speech.provider === 'local' ? 'Local' : `Gemini · ${data.speech.key_configured ? 'Đã lưu key' : 'Chưa lưu key'}`}</p><p className="text-gray-600">{data.note}</p></>}
  </section>
}
