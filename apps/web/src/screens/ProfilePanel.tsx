import { useEffect, useState } from 'react'
import { fetchMyProfile } from '@/api/users'
import { apiFetch, readJson } from '@/api/http'
import { API_DASHBOARD } from '@/config/api'
import { PinField } from '@/components/PinField'

export function ProfilePanel() {
  const [profile, setProfile] = useState({ name: '', email: '', phone: '' })
  const [ready, setReady] = useState(false)
  const [current, setCurrent] = useState('')
  const [pin, setPin] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  useEffect(() => { let alive = true; void fetchMyProfile().then(user => { if (alive) { setProfile({name:user.name,email:user.email || '',phone:user.phone || ''}); setReady(true) } }).catch(() => { if (alive) setMessage('Không tải được hồ sơ. Hãy tải lại trang.') }); return () => { alive = false } }, [])
  async function save(changePin: boolean) {
    if (changePin && pin !== confirm) { setMessage('PIN mới nhập lại chưa khớp.'); return }
    setBusy(true); setMessage('')
    try {
      await readJson(await apiFetch(`${API_DASHBOARD}/users/me${changePin ? '/pin' : ''}`, { method: changePin ? 'POST' : 'PATCH', headers:{'Content-Type':'application/json'},body:JSON.stringify(changePin ? {current_pin:current,new_pin:pin,confirm_pin:confirm} : {...profile,email:profile.email || null,phone:profile.phone || null}) }))
      if (changePin) { setCurrent(''); setPin(''); setConfirm('') }
      else window.dispatchEvent(new Event('profile.changed'))
      setMessage(changePin ? 'Đã đổi PIN.' : 'Đã lưu hồ sơ.')
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Không lưu được thay đổi.') }
    finally { setBusy(false) }
  }
  return <section className="space-y-4 rounded-2xl border bg-white p-4">
    <h2 className="font-bold">Hồ sơ của tôi</h2>
    <form onSubmit={e => { e.preventDefault(); void save(false) }}><fieldset disabled={busy || !ready} className="grid max-w-xl gap-3">
      <label>Tên hiển thị<input required maxLength={80} value={profile.name} onChange={e => setProfile({...profile,name:e.target.value})} className="mt-1 w-full rounded-lg border p-2" /></label>
      <label>Email<input type="email" maxLength={254} value={profile.email} onChange={e => setProfile({...profile,email:e.target.value})} className="mt-1 w-full rounded-lg border p-2" /></label>
      <label>Số điện thoại<input type="tel" maxLength={30} value={profile.phone} onChange={e => setProfile({...profile,phone:e.target.value})} className="mt-1 w-full rounded-lg border p-2" /></label>
      <button className="rounded-lg bg-[#1E4D38] p-2 text-white">Lưu hồ sơ</button>
    </fieldset></form>
    <form onSubmit={e => { e.preventDefault(); void save(true) }}><fieldset disabled={busy || !ready} className="grid max-w-xl gap-3 border-t pt-4">
      <h3 className="font-semibold">Đổi PIN đăng nhập</h3>
      <PinField label="PIN hiện tại" value={current} onChange={setCurrent} autoComplete="current-password" />
      <PinField label="PIN mới (4 chữ số)" value={pin} onChange={setPin} />
      <PinField label="Nhập lại PIN mới" value={confirm} onChange={setConfirm} />
      <button className="rounded-lg border p-2">Đổi PIN</button>
    </fieldset></form>
    {message && <p role="status">{message}</p>}
  </section>
}
