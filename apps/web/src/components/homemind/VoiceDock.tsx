import { AgentAudioVisualizerAura } from '@/components/agents-ui/agent-audio-visualizer-aura'
import { useNaturalVoice, type VoicePhase } from '@/hooks/useNaturalVoice'
import { cn } from '@/utils/cn'

const labels: Record<VoicePhase, string> = {
  idle: 'TRỢ LÝ GIỌNG NÓI', connecting: 'ĐANG KẾT NỐI', listening: 'ĐANG NGHE',
  standby: 'CHỜ “FRIDAY”',
  recording: 'ĐANG NGHE BẠN NÓI', transcribing: 'ĐANG NHẬN DẠNG', thinking: 'ĐANG XỬ LÝ',
  synthesizing: 'ĐANG CHUẨN BỊ TRẢ LỜI', speaking: 'ĐANG TRẢ LỜI',
}

export function VoiceDock({ variant = 'footer', className }: { variant?: 'footer' | 'header'; className?: string }) {
  const voice = useNaturalVoice()
  const active = voice.phase !== 'idle'
  const listening = voice.phase === 'listening' || voice.phase === 'recording'
  return <section aria-label="Hội thoại giọng nói" className={cn('min-w-0 flex-1', variant === 'footer' && 'border-t border-border p-3', className)}>
    <div className="flex min-w-0 items-center gap-2">
      <button type="button" onClick={() => active ? voice.close() : void voice.start()}
        aria-label={active ? 'Kết thúc phiên giọng nói' : 'Bắt đầu nói với HomeMate'} aria-pressed={active}
        className={cn('h-10 w-10 shrink-0 overflow-hidden rounded-full', listening && 'ring-2 ring-green-400')}>
        <AgentAudioVisualizerAura size="sm" state={voice.phase === 'speaking' ? 'speaking' : listening || !active ? 'listening' : 'thinking'}
          color="#22C55E" colorShift={0.2} themeMode="light" className="h-full w-full" />
      </button>
      <div className="min-w-0 flex-1">
        <span role="status" className="block text-[10px] font-semibold tracking-widest text-primary">{labels[voice.phase]}</span>
        <div role="log" aria-label="Nội dung giọng nói" aria-live="polite" className="max-h-28 space-y-0.5 overflow-y-auto break-words text-[11px] leading-snug">
          {voice.transcript && <p className="text-text-secondary">Bạn: {voice.transcript}</p>}
          {voice.reply && <p className="whitespace-pre-wrap text-text-primary">HomeMate: {voice.reply}</p>}
          {!active && !voice.reply && <p className="text-text-muted">Nhấn Aura một lần rồi nói tự nhiên</p>}
          {listening && <p className="text-text-muted">Bạn cứ nói, không cần nhấn gửi.</p>}
          {voice.phase === 'speaking' && <p className="text-text-muted">Bạn có thể nói chen để ngắt lời.</p>}
          {voice.notice && <p className="text-text-muted">{voice.notice}</p>}
          {voice.error && <p role="alert" className="text-danger">{voice.error}</p>}
        </div>
      </div>
      {voice.phase === 'speaking' && <button type="button" onClick={voice.stopSpeaking} className="shrink-0 text-xs text-primary">Dừng đọc</button>}
      {!active && <button type="button" onClick={() => void voice.start(true)}
        className="shrink-0 text-xs text-primary" aria-label="Bật chờ tên Friday">Bật Friday</button>}
    </div>
  </section>
}
