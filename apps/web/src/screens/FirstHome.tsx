import { useState } from 'react'
import { PinField } from '@/components/PinField'
import { apiFetch, readJson } from '@/api/http'
import { API_DASHBOARD } from '@/config/api'

export function FirstHome() {
  const [name,setName] = useState('')
  const [owner,setOwner] = useState('')
  const [pin,setPin] = useState('')
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  async function create() {setBusy(true);setError('');try {
    await readJson(await apiFetch(`${API_DASHBOARD}/homes/first`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,admin_name:owner,pin})}))
    window.location.assign('/login')
  } catch(e) {setError(e instanceof Error ? e.message : 'Không tạo được nhà.');setBusy(false)}}
  return <main className="flex min-h-screen items-center justify-center bg-[#F4F6F3] p-4"><section className="w-full max-w-lg space-y-4 rounded-2xl border bg-white p-6">
    <h1 className="text-xl font-bold text-[#1E4D38]">Tạo nhà đầu tiên</h1>
    <p>Hub chưa có nhà. Tạo nhà và tài khoản chủ nhà để bắt đầu; có thể thêm phòng và thiết bị sau.</p>
    <form onSubmit={e=>{e.preventDefault();void create()}}><fieldset disabled={busy} className="space-y-3">
      <label className="block">Tên nhà<input required maxLength={80} value={name} onChange={e=>setName(e.target.value)} className="mt-1 w-full rounded-lg border p-2" /></label>
      <label className="block">Tên chủ nhà<input required maxLength={80} value={owner} onChange={e=>setOwner(e.target.value)} className="mt-1 w-full rounded-lg border p-2" /></label>
      <PinField label="PIN admin (4 chữ số)" value={pin} onChange={setPin} />
      <button className="w-full rounded-lg bg-[#1E4D38] p-2 text-white">{busy?'Đang tạo…':'Tạo nhà và kích hoạt hub'}</button>
    </fieldset></form>{error && <p role="alert">{error}</p>}
  </section></main>
}
