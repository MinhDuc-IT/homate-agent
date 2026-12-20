import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiFetch, readJson } from '@/api/http'
import { API_DASHBOARD } from '@/config/api'
import { useSession } from '@/context/SessionContext'

type Model = { id: string; name: string; kind: string; controls: { label: string }[] }
type Installed = { id: string; name: string; room_id: string; model_name: string | null; adapter: string; aliases: string[]; knowledge_status: string | null; knowledge_error: string | null }
const base = `${API_DASHBOARD}/inventory`

export function InventoryPanel() {
  const { isAdmin, rooms, reloadHome } = useSession()
  const [models, setModels] = useState<Model[]>([])
  const [installed, setInstalled] = useState<Installed[]>([])
  const [roomLabel, setRoomLabel] = useState('')
  const [modelId, setModelId] = useState('')
  const [roomId, setRoomId] = useState('')
  const [name, setName] = useState('')
  const [adapter, setAdapter] = useState('simulator')
  const [selected, setSelected] = useState('')
  const [editName, setEditName] = useState('')
  const [editRoom, setEditRoom] = useState('')
  const [aliases, setAliases] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const load = useCallback(async () => {
    const [catalog, devices] = await Promise.all([
      apiFetch(`${base}/models`).then(readJson<Model[]>), apiFetch(`${base}/devices`).then(readJson<Installed[]>),
    ])
    setModels(catalog); setInstalled(devices)
  }, [])
  useEffect(() => {
    void load().catch(error => setMessage(String(error)))
    const timer = window.setInterval(() => void load().catch(() => undefined), 5000)
    return () => window.clearInterval(timer)
  }, [load])
  const input = 'mt-1 w-full rounded-lg border p-2'
  const button = 'rounded-lg bg-[#1E4D38] px-3 py-2 text-white disabled:opacity-50'
  async function run(path: string, method: string, data?: unknown) {
    if (!isAdmin) return false
    setBusy(true); setMessage('')
    try {
      await readJson(await apiFetch(base + path, { method, headers: { 'Content-Type': 'application/json' }, body: data === undefined ? undefined : JSON.stringify(data) }))
      await load(); await reloadHome(); setMessage('Đã cập nhật.'); return true
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Không cập nhật được'); return false }
    finally { setBusy(false) }
  }
  const model = models.find(item => item.id === modelId)
  return <section className="max-w-3xl space-y-5 rounded-2xl border bg-white p-5 text-sm">
    <h2 className="text-lg font-bold">Phòng và thiết bị của nhà</h2>
    <p>Danh mục dùng model tham chiếu để mô phỏng, không xác nhận phần cứng thật hoặc tích hợp đầy đủ tính năng của hãng. <Link to="/devices" className="underline">Điều khiển thiết bị</Link></p>
    {!isAdmin && <p>Chỉ admin được thêm, sửa hoặc gỡ thiết bị.</p>}
    {isAdmin && <fieldset disabled={busy} className="space-y-5">
      <form onSubmit={e => { e.preventDefault(); void run('/rooms', 'POST', { label: roomLabel }).then(ok => { if (ok) setRoomLabel('') }) }} className="space-y-2">
        <label className="block">Tên phòng mới<input className={input} required maxLength={80} value={roomLabel} onChange={e => setRoomLabel(e.target.value)} /></label>
        <button className={button}>Thêm phòng</button>
      </form>
      <form className="space-y-2 border-t pt-4" onSubmit={e => { e.preventDefault(); void run('/devices', 'POST', { model_id: modelId, room_id: roomId || rooms[0]?.id, name, adapter }).then(ok => { if (ok) setName('') }) }}>
        <h3 className="font-bold">Thêm thiết bị từ danh mục</h3>
        <label className="block">Model<select className={input} required value={modelId} onChange={e => setModelId(e.target.value)}><option value="">Chọn model và nhóm điều khiển</option>{models.map(item => <option key={item.id} value={item.id}>{item.name} · {item.controls.map(control => control.label).join(', ')}</option>)}</select></label>
        {model && <p>HomeMate hỗ trợ: {model.controls.map(control => control.label).join(', ')}.</p>}
        <label className="block">Tên thiết bị<input className={input} required maxLength={80} value={name} onChange={e => setName(e.target.value)} /></label>
        <label className="block">Phòng<select className={input} required value={roomId || rooms[0]?.id || ''} onChange={e => setRoomId(e.target.value)}>{!rooms.length && <option value="">Hãy thêm phòng trước</option>}{rooms.map(room => <option key={room.id} value={room.id}>{room.label}</option>)}</select></label>
        <label className="block">Kết nối<select className={input} value={adapter} onChange={e => setAdapter(e.target.value)}><option value="simulator">Simulator trong hub</option><option value="mqtt">MQTT</option></select></label>
        <p>{adapter === 'mqtt' ? 'Thiết bị chỉ online khi thiết bị MQTT thật hoặc giả lập phát heartbeat đúng ID được cấp. Thêm vào nhà không tự tạo phần cứng MQTT.' : 'Simulator tạo thiết bị ảo có thể điều khiển ngay, không cần phần cứng.'} Tài liệu model sẽ nạp nền, không chặn điều khiển.</p>
        <button className={button} disabled={!rooms.length}>Thêm thiết bị</button>
      </form>
    </fieldset>}
    <div className="space-y-2 border-t pt-4"><h3 className="font-bold">Thiết bị đã thêm</h3>
      {!installed.length && <p>Nhà chưa có thiết bị. Admin có thể thêm phòng và thiết bị ở trên.</p>}
      {installed.map(device => <div key={device.id} className="rounded-lg border p-3">
        <p className="font-semibold">{device.name} · {rooms.find(room => room.id === device.room_id)?.label}</p>
        <p>{device.model_name || 'Chưa gán model'} · {device.adapter}</p>
        <p className="break-all text-xs text-gray-500">ID: {device.id}</p>
        {device.knowledge_status && <p>Tài liệu: {({ pending: 'Chờ nạp', processing: 'Đang nạp', ready: 'Sẵn sàng', error: 'Nạp chưa thành công' })[device.knowledge_status] || device.knowledge_status}</p>}
        {device.knowledge_error && <p>{device.knowledge_error}</p>}
        {isAdmin && <div className="mt-2 flex gap-2">
          <button type="button" disabled={busy} className="underline" onClick={() => { setSelected(device.id); setEditName(device.name); setEditRoom(device.room_id); setAliases(device.aliases.join(', ')) }}>Sửa vị trí/tên</button>
          <button type="button" disabled={busy} className="underline" onClick={() => { if (window.confirm(`Gỡ “${device.name}” khỏi nhà?`)) void run(`/devices/${device.id}`, 'DELETE') }}>Gỡ thiết bị</button>
          {device.knowledge_status === 'error' && <button type="button" disabled={busy} className="underline" onClick={() => void run(`/devices/${device.id}/knowledge/retry`, 'POST')}>Nạp lại tài liệu</button>}
        </div>}
      </div>)}
    </div>
    {isAdmin && selected && <form className="space-y-2 border-t pt-4" onSubmit={e => { e.preventDefault(); void run(`/devices/${selected}`, 'PATCH', { name: editName, room_id: editRoom, aliases: aliases.split(',').map(s => s.trim()).filter(Boolean) }).then(ok => { if (ok) setSelected('') }) }}>
      <label className="block">Tên mới<input className={input} value={editName} onChange={e => setEditName(e.target.value)} required maxLength={80} /></label>
      <label className="block">Chuyển đến phòng<select className={input} value={editRoom} onChange={e => setEditRoom(e.target.value)}>{rooms.map(room => <option key={room.id} value={room.id}>{room.label}</option>)}</select></label>
      <label className="block">Tên gọi khác, cách nhau bằng dấu phẩy<input className={input} value={aliases} onChange={e => setAliases(e.target.value)} /></label>
      <button className={button} disabled={busy}>Lưu thiết bị</button>
    </form>}
    {message && <p role="status">{message}</p>}
  </section>
}
