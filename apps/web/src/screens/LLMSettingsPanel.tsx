import { useEffect, useState } from 'react'
import { apiFetch, readJson } from '@/api/http'
import { useSession } from '@/context/SessionContext'

type Provider = 'openai' | 'openrouter'
type Preferences = { source: 'environment' | 'home'; provider: Provider; model: string; key_configured: boolean;
  environment: { provider: Provider; model: string; key_configured: boolean } }
const base = '/api/dashboard/llm'
export function LLMSettingsPanel() {
  const { isAdmin } = useSession()
  const [settings, setSettings] = useState<Preferences | null>(null)
  const [key, setKey] = useState('')
  const [remove, setRemove] = useState(false)
  const [visible, setVisible] = useState(false)
  const [busy, setBusy] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [message, setMessage] = useState('')
  useEffect(() => {
    const abort = new AbortController()
    void apiFetch(base + '/preferences', { signal: abort.signal }).then(readJson<Preferences>).then(setSettings)
      .catch((e: unknown) => { if (!abort.signal.aborted) setMessage(e instanceof Error ? e.message : 'Không tải được cấu hình LLM.') })
    return () => abort.abort()
  }, [])
  const change = (patch: Partial<Preferences>) => { setSettings(s => s && ({ ...s, ...patch })); setDirty(true); setMessage('') }
  const save = async () => {
    if (!settings) return
    setBusy(true); setMessage('')
    try {
      const result = await readJson<Preferences>(await apiFetch(base + '/preferences', { method: 'PUT',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ source: settings.source,
          provider: settings.provider, model: settings.model, api_key: key || undefined, remove_key: remove }) }))
      setSettings(result); setKey(''); setVisible(false); setRemove(false); setDirty(false)
      setMessage('Đã lưu cấu hình LLM cho nhà.')
    } catch (e) { setMessage(e instanceof Error ? e.message : 'Không lưu được cấu hình.') }
    finally { setBusy(false) }
  }
  const test = async () => {
    setBusy(true); setMessage('')
    try {
      const result = await readJson<{ message: string }>(await apiFetch(base + '/test', { method: 'POST' }))
      setMessage(result.message)
    } catch (e) { setMessage(e instanceof Error ? e.message : 'Không kết nối được model.') }
    finally { setBusy(false) }
  }
  const input = 'mt-1 w-full rounded-lg border border-[#DCE6DD] bg-white p-2 text-sm disabled:bg-gray-100'
  return <section className="max-w-3xl space-y-4 rounded-2xl border border-[#E6ECE3] bg-white p-5 text-sm">
    <h2 className="text-lg font-bold">Model AI của nhà</h2>
    <p>Dùng chung cho mọi thành viên và cả hội thoại chữ lẫn giọng nói. Chỉ admin được thay đổi.</p>
    {settings && <>
      <label className="block">Nguồn cấu hình<select className={input} disabled={!isAdmin || busy} value={settings.source} onChange={e => change({ source: e.target.value as Preferences['source'] })}>
        <option value="environment">Mặc định của hub</option><option value="home">Cấu hình riêng của nhà</option>
      </select></label>
      {settings.source === 'environment' ? <p>Đang dùng {settings.environment.provider} · {settings.environment.model} · {settings.environment.key_configured ? 'Đã có key mặc định' : 'Chưa có key mặc định'}.</p> : <>
        <label className="block">Dịch vụ LLM<select className={input} disabled={!isAdmin || busy} value={settings.provider} onChange={e => {
          const provider = e.target.value as Provider
          change({ provider, model: provider === 'openai' ? 'gpt-4o-mini' : 'openai/gpt-4o-mini' }); setKey(''); setRemove(false)
        }}><option value="openai">OpenAI</option><option value="openrouter">OpenRouter</option></select></label>
        <label className="block">Tên model<input className={input} disabled={!isAdmin || busy} value={settings.model} maxLength={160} onChange={e => change({ model: e.target.value })} placeholder="gpt-4o-mini" /></label>
        <p>{settings.key_configured ? 'Đã lưu key riêng. Để trống để giữ key cùng dịch vụ.' : 'Chưa có key riêng.'} Đổi dịch vụ cần nhập key mới.</p>
        {isAdmin && <label className="block">API key LLM<div className="flex items-center gap-2">
          <input className={input} type={visible ? 'text' : 'password'} autoComplete="new-password" value={key} disabled={busy} maxLength={512} placeholder="Nhập key mới" onChange={e => { setKey(e.target.value); setDirty(true) }} />
          <button type="button" aria-label={visible ? 'Ẩn API key LLM' : 'Hiện API key LLM'} onClick={() => setVisible(v => !v)}>{visible ? 'Ẩn' : 'Hiện'}</button>
        </div></label>}
        <p>Key riêng lỗi hoặc bị xóa sẽ dừng yêu cầu AI; hệ thống không tự dùng key mặc định thay thế.</p>
      </>}
      {isAdmin && <>
        {settings.key_configured && <label className="block"><input type="checkbox" checked={remove} disabled={busy} onChange={e => { setRemove(e.target.checked); setDirty(true) }} /> Xóa key riêng đã lưu</label>}
        <div className="flex gap-3">
          <button className="rounded-lg bg-[#1D513D] px-4 py-2 text-white disabled:opacity-50" disabled={busy || !dirty} onClick={() => void save()}>Lưu cấu hình LLM</button>
          <button className="rounded-lg border px-4 py-2 disabled:opacity-50" disabled={busy || dirty} onClick={() => void test()}>Kiểm tra kết nối</button>
        </div>
        <p className="text-xs text-gray-600">Lưu trước khi kiểm tra. Kiểm tra sẽ gửi một câu ngắn tới model và có thể phát sinh phí. Thay đổi áp dụng từ yêu cầu LLM tiếp theo.</p>
      </>}
    </>}
    {message && <p role="status">{message}</p>}
  </section>
}
