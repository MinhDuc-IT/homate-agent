import { useEffect, useState } from 'react'
import { API_DASHBOARD } from '@/config/api'
import { apiFetch, readJson } from '@/api/http'
import { fetchHomes, fetchHome, type HomeSummary, type HomeMember } from '@/api/home'
import { PinField } from '@/components/PinField'
import { useSession } from '@/context/SessionContext'

export function HomesPanel() {
  const { isAdmin } = useSession()
  const [homes, setHomes] = useState<HomeSummary[]>([])
  const [name, setName] = useState('')
  const [adminName, setAdminName] = useState('')
  const [pin, setPin] = useState('')
  const [showPin, setShowPin] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [switching, setSwitching] = useState(false)
  const [targetId, setTargetId] = useState('')
  const [admins, setAdmins] = useState<HomeMember[]>([])
  const [targetUser, setTargetUser] = useState('')
  const [targetPin, setTargetPin] = useState('')
  useEffect(() => {
    let alive = true
    if (targetId) void fetchHome(targetId).then(home => {if (alive) setAdmins(home.members.filter(member => member.role === 'admin'))}).catch(() => {if (alive) setMessage('Không tải được admin nhà đích.')})
    return () => {alive = false}
  },[targetId])
  useEffect(() => { void fetchHomes().then(setHomes).catch(error => setMessage(String(error))) }, [])
  async function create(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setMessage('')
    try {
      await readJson(await apiFetch(`${API_DASHBOARD}/homes`, { method: 'POST',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, admin_name: adminName, pin }) }))
      setHomes(await fetchHomes()); setName(''); setAdminName(''); setPin(''); setShowPin(false)
      setMessage('Đã tạo nhà trống. Bạn có thể chuyển hub sang nhà mới để đăng nhập.')
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Không tạo được nhà') }
    finally { setBusy(false) }
  }
  async function activate(home: HomeSummary) {
    if (!window.confirm(`Chuyển hub sang “${home.name}”? Nhà hiện tại sẽ dừng tự động hóa và mọi phiên cần đăng nhập lại.`)) return
    setBusy(true); setMessage('')
    try {
      await readJson(await apiFetch(`${API_DASHBOARD}/homes/${home.id}/activate`, { method: 'POST', headers:{'Content-Type':'application/json'},body:JSON.stringify({user_id:targetUser || admins[0]?.id,pin:targetPin}) }))
      window.location.assign('/login')
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Không chuyển được nhà'); setBusy(false) }
  }
  return <section className="max-w-3xl space-y-5 rounded-2xl border bg-white p-5 text-sm">
    <h2 className="text-lg font-bold">Nhà hub đang phục vụ</h2>
    <p>Mỗi lúc hub chỉ phục vụ một nhà. Nhà mới chưa có phòng, thiết bị hoặc mô hình 3D.</p>
    <ul className="space-y-2">{homes.map(home => <li key={home.id} className="flex items-center justify-between rounded-xl border p-3">
      <span>{home.name}{home.active && ' · Đang hoạt động'}</span>
      {!home.active && <span className="text-gray-500">Chưa hoạt động</span>}
    </li>)}</ul>
    {isAdmin && <div className="space-y-3 border-t pt-4">
      <button disabled={busy} onClick={() => setSwitching(value => !value)} className="rounded-lg border p-2">{switching ? 'Hủy đổi nhà' : 'Đổi nhà kết nối'}</button>
      {switching && <form onSubmit={e => {e.preventDefault(); const home = homes.find(item => item.id === targetId); if (home) void activate(home)}}><fieldset disabled={busy} className="grid gap-3">
        <p>Đây là thao tác quản trị khi chuyển hub sang nhà khác. Lịch và kết nối nhà cũ sẽ dừng sau khi chuyển; các phiên cần đăng nhập lại. Đăng xuất thông thường không dừng hub.</p>
        <label>Nhà đích<select required value={targetId} onChange={e => {setAdmins([]);setTargetUser('');setTargetPin('');setTargetId(e.target.value)}} className="mt-1 w-full rounded-lg border p-2"><option value="">Chọn nhà</option>{homes.filter(item => !item.active).map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <label>Admin nhà đích<select required value={targetUser || admins[0]?.id || ''} onChange={e => setTargetUser(e.target.value)} className="mt-1 w-full rounded-lg border p-2"><option value="">Chọn admin</option>{admins.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <PinField label="PIN admin nhà đích" value={targetPin} onChange={setTargetPin} autoComplete="current-password" />
        <button disabled={!admins.length} className="rounded-lg bg-[#1E4D38] p-2 text-white">Xác thực và chuyển hub</button>
      </fieldset></form>}
    </div>}
    {isAdmin && <form onSubmit={event => void create(event)} className="space-y-3 border-t pt-4">
      <h3 className="font-bold">Tạo nhà mới</h3>
      <label className="block">Tên nhà<input className="mt-1 w-full rounded-lg border p-2" value={name} onChange={e => setName(e.target.value)} required maxLength={80} disabled={busy} /></label>
      <label className="block">Tên admin ban đầu<input className="mt-1 w-full rounded-lg border p-2" value={adminName} onChange={e => setAdminName(e.target.value)} required maxLength={80} disabled={busy} /></label>
      <div>
        <label htmlFor="home-admin-pin" className="block">PIN admin (4 chữ số)</label>
        <div className="relative mt-1">
          <input id="home-admin-pin" className="w-full rounded-lg border p-2 pr-12" type={showPin ? 'text' : 'password'} inputMode="numeric" autoComplete="new-password" placeholder="Nhập PIN gồm 4 chữ số" maxLength={4} value={pin} onChange={e => setPin(e.target.value.replace(/\D/g, '').slice(0, 4))} required pattern="[0-9]{4}" disabled={busy} />
          <button type="button" aria-label={showPin ? 'Ẩn PIN' : 'Hiện PIN'} aria-pressed={showPin} title={showPin ? 'Ẩn PIN' : 'Hiện PIN'} disabled={busy} onClick={() => setShowPin(value => !value)} className="absolute inset-y-0 right-0 flex w-11 items-center justify-center rounded-r-lg text-gray-500 hover:text-[#1E4D38] focus-visible:outline-2 focus-visible:outline-[#1E4D38] disabled:opacity-50">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              {showPin ? <><path d="m3 3 18 18M10.6 10.6a2 2 0 0 0 2.8 2.8M9.9 5.2A11 11 0 0 1 12 5c7 0 10 7 10 7a17 17 0 0 1-3.1 4.2M6.2 6.2A17 17 0 0 0 2 12s3 7 10 7a11 11 0 0 0 5.8-1.6" /></> : <><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7S2 12 2 12Z" /><circle cx="12" cy="12" r="3" /></>}
            </svg>
          </button>
        </div>
      </div>
      <button className="rounded-lg bg-[#1E4D38] px-4 py-2 text-white disabled:opacity-50" disabled={busy}>Tạo nhà</button>
    </form>}
    {message && <p role="status">{message}</p>}
  </section>
}
