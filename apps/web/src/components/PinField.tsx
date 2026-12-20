import { useId, useState } from 'react'

export function PinField({ label, value, onChange, disabled = false, autoComplete = 'new-password', required = true }: { label: string; value: string; onChange: (value: string) => void; disabled?: boolean; autoComplete?: string; required?: boolean }) {
  const id = useId()
  const [visible, setVisible] = useState(false)
  return <div>
    <label htmlFor={id} className="block text-sm">{label}</label>
    <div className="relative mt-1">
      <input id={id} type={visible ? 'text' : 'password'} inputMode="numeric" autoComplete={autoComplete} required={required} pattern="[0-9]{4}" maxLength={4} placeholder="Nhập PIN gồm 4 chữ số" value={value} disabled={disabled} onChange={e => onChange(e.target.value.replace(/\D/g, '').slice(0, 4))} className="w-full rounded-lg border p-2 pr-12" />
      <button type="button" aria-label={visible ? `Ẩn ${label}` : `Hiện ${label}`} aria-pressed={visible} disabled={disabled} onClick={() => setVisible(v => !v)} className="absolute inset-y-0 right-0 flex w-11 items-center justify-center text-gray-500">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7S2 12 2 12Z" /><circle cx="12" cy="12" r="3" />{visible && <path d="m3 3 18 18" />}</svg>
      </button>
    </div>
  </div>
}
