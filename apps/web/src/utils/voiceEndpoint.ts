/** Acoustic endpointing only: never interprets commands or confirmation words.
 * Input: 20ms mono float frames at 16kHz. Keep speech onset in a pre-roll buffer.
 */
export class VoiceEndpoint {
  private before: Float32Array[] = []
  private active = false
  private onset = 0
  private voiced = 0
  private quiet = 0
  private frames = 0
  private noise = .002
  private interrupting = false
  private onSpeech?: () => void
  private silenceFrames: number

  setPlayback(playing: boolean) {
    if (this.interrupting === playing) return
    if (!this.active) this.reset()
    this.interrupting = playing
  }

  private emit: (type: 'start' | 'audio' | 'end' | 'discard' | 'limit', frame?: Float32Array) => void
  constructor(emit: (type: 'start' | 'audio' | 'end' | 'discard' | 'limit', frame?: Float32Array) => void,
    onSpeech?: () => void, silenceFrames = 35) {
    this.emit = emit; this.onSpeech = onSpeech; this.silenceFrames = silenceFrames
  }

  reset() {
    this.before = []; this.active = false; this.onset = 0
    this.voiced = 0; this.quiet = 0; this.frames = 0
  }

  push(frame: Float32Array) {
    const rms = Math.sqrt(frame.reduce((sum, value) => sum + value * value, 0) / frame.length)
    const speech = rms > Math.max(this.interrupting ? .035 : .012, this.noise * (this.interrupting ? 5 : 3))
    if (speech) this.onSpeech?.()
    if (!this.active) {
      if (!speech) this.noise = this.noise * .97 + rms * .03
      this.before.push(frame)
      if (this.before.length > 12) this.before.shift()
      this.onset = speech ? this.onset + 1 : 0
      if (this.onset < (this.interrupting ? 12 : 3)) return
      this.active = true; this.voiced = this.onset; this.frames = this.before.length
      this.emit('start')
      for (const part of this.before) this.emit('audio', part)
      this.before = []
      return
    }
    this.frames++
    this.voiced += speech ? 1 : 0
    this.quiet = speech ? 0 : this.quiet + 1
    this.emit('audio', frame)
    if (this.quiet >= this.silenceFrames || this.frames >= 2250) {
      const completed = this.voiced >= 6
      const tooLong = this.frames >= 2250 && this.quiet < this.silenceFrames
      this.reset()
      this.emit(tooLong ? 'limit' : completed ? 'end' : 'discard')
    }
  }
}

export function pcm16(frame: Float32Array): ArrayBuffer {
  const buffer = new ArrayBuffer(frame.length * 2)
  const view = new DataView(buffer)
  frame.forEach((value, index) => {
    const sample = Math.max(-1, Math.min(1, value))
    view.setInt16(index * 2, sample * (sample < 0 ? 32768 : 32767), true)
  })
  return buffer
}
