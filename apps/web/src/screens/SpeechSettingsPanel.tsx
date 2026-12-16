import { useEffect, useRef, useState } from 'react'
import { apiFetch, readJson, parseError } from '@/api/http'
import { useSession } from '@/context/SessionContext'
import { API_DASHBOARD } from '@/config/api'

type Preferences = { provider: 'local' | 'gemini'; voice: string; style: string; contextual: boolean; key_configured: boolean }
// Vietnamese descriptions of Google's prebuilt voice characteristics:
// https://firebase.google.com/docs/ai-logic/generate-speech
const voices = [
  { id: 'Kore', label: 'Kore — Dứt khoát, chắc giọng' },
  { id: 'Aoede', label: 'Aoede — Nhẹ nhàng, thoải mái' },
  { id: 'Puck', label: 'Puck — Vui tươi, phấn chấn' },
  { id: 'Charon', label: 'Charon — Thiên về thuyết minh, truyền đạt thông tin' },
  { id: 'Fenrir', label: 'Fenrir — Hào hứng, sôi nổi' },
]
const samples = {
  greeting: ['Chào hỏi', 'Mình đây. Bạn cần mình giúp gì nào?'],
  success: ['Hoàn tất', 'Mình tắt hết đèn phòng khách rồi nhé.'],
  clarification: ['Hỏi rõ', 'Bạn muốn chỉnh điều hòa phòng khách hay phòng ngủ?'],
  confirmation: ['Xác nhận', 'Mình sẽ tắt các thiết bị trong nhà, trừ camera. Bạn đồng ý chứ?'],
  error: ['Báo lỗi', 'Rèm đang mất kết nối nên mình chưa đóng được. Bạn kiểm tra nguồn giúp mình nhé.'],
  guidance: ['Hướng dẫn', 'Để tiết kiệm điện, bạn có thể đặt điều hòa ở 26 độ và đóng kín cửa phòng.'],
} as const
type Context = keyof typeof samples
const base = `${API_DASHBOARD}/speech`

export function SpeechSettingsPanel() {
  const { isAdmin } = useSession()
  const [settings, setSettings] = useState<Preferences | null>(null)
  const [key, setKey] = useState('')
  const [removeKey, setRemoveKey] = useState(false)
  const [context, setContext] = useState<Context>('greeting')
  const [text, setText] = useState<string>(samples.greeting[1])
  const [busy, setBusy] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [message, setMessage] = useState('')
  const [audioUrl, setAudioUrl] = useState('')
  const controller = useRef<AbortController | null>(null)
  const url = useRef('')
  useEffect(() => {
    const abort = new AbortController()
    void apiFetch(`${base}/preferences`, { signal: abort.signal }).then(readJson<Preferences>)
      .then(setSettings).catch((error: unknown) => { if (!abort.signal.aborted) setMessage(error instanceof Error ? error.message : 'Không tải được cấu hình') })
    return () => { abort.abort(); controller.current?.abort(); if (url.current) URL.revokeObjectURL(url.current) }
  }, [])
  const change = (patch: Partial<Preferences>) => { setSettings(value => value && ({ ...value, ...patch })); setDirty(true); setAudioUrl('') }
  const save = async () => {
    if (!settings || !isAdmin) return
    setBusy(true); setMessage('')
    try {
      const value = await readJson<Preferences>(await apiFetch(`${base}/preferences`, { method: 'PUT',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ provider: settings.provider,
          voice: settings.voice, style: settings.style, contextual: settings.contextual, api_key: key || undefined, remove_key: removeKey }) }))
      setSettings(value); setKey(''); setRemoveKey(false); setDirty(false); setMessage('Đã lưu. Bạn có thể nghe thử bên dưới.')
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Không lưu được cấu hình') }
    finally { setBusy(false) }
  }
  const preview = async () => {
    if (!isAdmin) return
    controller.current?.abort()
    const abort = new AbortController(); controller.current = abort
    setBusy(true); setMessage(''); setAudioUrl('')
    try {
      const response = await apiFetch(`${base}/preview`, { method: 'POST', signal: abort.signal,
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, context }) })
      if (!response.ok) throw new Error(await parseError(response))
      const blob = await response.blob()
      if (abort.signal.aborted) return
      if (url.current) URL.revokeObjectURL(url.current)
      url.current = URL.createObjectURL(blob); setAudioUrl(url.current)
      setMessage('Audio đã sẵn sàng. Nhấn phát để nghe; đây là giọng nói AI.')
    } catch (error) { if (!abort.signal.aborted) setMessage(error instanceof Error ? error.message : 'Không tạo được giọng đọc') }
    finally { if (!abort.signal.aborted) setBusy(false) }
  }
  const inputClass = 'mt-1 w-full rounded-lg border border-[#DCE6DD] bg-white p-2 text-sm'
  return <section className="max-w-3xl space-y-4 rounded-2xl border border-[#E6ECE3] bg-white p-5 text-sm">
    <h2 className="text-lg font-bold">Giọng nói của nhà · Nghe thử TTS</h2>
    <p>Cấu hình dùng chung cho mọi thành viên trong nhà. Chỉ admin được thay đổi và nghe thử. Thay đổi áp dụng ở lần tạo giọng tiếp theo.</p>
    {settings && <>
      {!isAdmin && <p>Bạn đang xem cấu hình giọng nói của nhà. Hãy nhờ admin nếu muốn thay đổi.</p>}
      <div className="grid gap-4 sm:grid-cols-2">
        <label>Dịch vụ<select className={inputClass} value={settings.provider} disabled={!isAdmin || busy} onChange={e => change({ provider: e.target.value as Preferences['provider'] })}>
          <option value="local">Local · Piper</option><option value="gemini">Cloud · Gemini TTS</option>
        </select></label>
        <label>Phong cách<select className={`${inputClass} disabled:cursor-not-allowed disabled:bg-gray-100 disabled:text-gray-500`} value={settings.style} disabled={!isAdmin || busy || settings.provider === 'local'} onChange={e => change({ style: e.target.value })}>
          <option value="natural">Tự nhiên</option><option value="friendly">Thân thiện</option><option value="calm">Nhẹ nhàng</option>
        </select></label>
      </div>
      {settings.provider === 'gemini' && <div className="space-y-3 rounded-xl bg-[#F1F6F0] p-3">
        <p>Gemini 3.8 Flash-Lite TTS · Nội dung đọc sẽ gửi tới Google và có thể phát sinh phí trên tài khoản Google do admin cấu hình.</p>
        <label className="block">Giọng<select className={inputClass} disabled={!isAdmin || busy} value={settings.voice} onChange={e => change({ voice: e.target.value })}>
          {voices.map(v => <option key={v.id} value={v.id}>{v.label}</option>)}
        </select></label>
        {isAdmin && <label className="block">API key Gemini {settings.key_configured ? '(đã lưu; để trống để giữ)' : '(chưa lưu)'}
          <input type="password" autoComplete="new-password" className={inputClass} value={key} disabled={!isAdmin || busy} maxLength={512}
            onChange={e => { setKey(e.target.value); setDirty(true) }} />
        </label>}
      </div>}
      {isAdmin && settings.key_configured && <label className="block"><input type="checkbox" disabled={!isAdmin || busy} checked={removeKey} onChange={e => { setRemoveKey(e.target.checked); setDirty(true) }} /> Xóa key đã lưu (chọn Local trước khi xóa)</label>}
      <label className={`block ${settings.provider === 'local' ? 'text-gray-500' : ''}`}><input type="checkbox" disabled={!isAdmin || busy || settings.provider === 'local'} checked={settings.provider === 'gemini' && settings.contextual} onChange={e => change({ contextual: e.target.checked })} /> Điều chỉnh giọng điệu theo ngữ cảnh</label>
      <p className="text-xs text-gray-600">{settings.provider === 'local' ? 'Piper local dùng giọng đọc cố định, chưa hỗ trợ phong cách hoặc giọng điệu theo ngữ cảnh.' : 'Phong cách và giọng điệu áp dụng cho Gemini.'} Ngữ cảnh dưới đây chọn nội dung mẫu để nghe thử, không thực thi thiết bị.</p>
      <button className="rounded-lg bg-[#1E4D38] px-4 py-2 text-white disabled:opacity-50" disabled={!isAdmin || busy || !dirty} onClick={() => void save()}>Lưu cấu hình</button>
      <hr />
      <label className="block">Ngữ cảnh<select className={inputClass} disabled={!isAdmin || busy} value={context} onChange={e => {
        const next = e.target.value as Context; setContext(next); setText(samples[next][1]); setAudioUrl('')
      }}>{Object.entries(samples).map(([value, [label]]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <label className="block">Nội dung đọc<textarea className={inputClass} rows={3} maxLength={600} disabled={!isAdmin || busy} value={text} onChange={e => { setText(e.target.value); setAudioUrl('') }} /></label>
      <button className="rounded-lg bg-[#1E4D38] px-4 py-2 text-white disabled:opacity-50" disabled={!isAdmin || busy || dirty || !text.trim()} onClick={() => void preview()}>{busy ? 'Đang xử lý…' : 'Tạo giọng đọc / kiểm tra kết nối'}</button>
      {dirty && <p>Hãy lưu thay đổi trước khi nghe thử.</p>}
      {audioUrl && <audio key={audioUrl} className="w-full" controls src={audioUrl} />}
    </>}
    {message && <p role="status" className="rounded-lg bg-[#F1F6F0] p-3">{message}</p>}
  </section>
}
