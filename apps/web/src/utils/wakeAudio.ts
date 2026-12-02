/** Bounded two-second PCM ring and 100ms packets for streaming KWS. */
export class WakeAudio {
  samples = 0
  epoch = 0
  private ring: { start: number; frame: Float32Array }[] = []
  private batch: Float32Array[] = []

  reset(epoch: number) { this.epoch = epoch; this.samples = 0; this.ring = []; this.batch = [] }

  push(frame: Float32Array): ArrayBuffer | null {
    this.ring.push({ start: this.samples, frame }); this.samples += frame.length
    while (this.ring.length && this.samples - this.ring[0].start > 32000) this.ring.shift()
    this.batch.push(frame)
    if (this.batch.length < 5) return null
    const packet = new ArrayBuffer(8 + this.batch.reduce((n, f) => n + f.length * 2, 0))
    const view = new DataView(packet)
    view.setUint32(0, 0x4b575331); view.setUint32(4, this.epoch, true)
    let offset = 8
    for (const part of this.batch) for (const value of part) {
      const sample = Math.max(-1, Math.min(1, value))
      view.setInt16(offset, sample * (sample < 0 ? 32768 : 32767), true); offset += 2
    }
    this.batch = []
    return packet
  }

  tail(endSample: number): Float32Array[] {
    if (!Number.isInteger(endSample) || endSample < (this.ring[0]?.start || 0) || endSample > this.samples) {
      throw new Error('Audio chuyển tiếp đã quá trễ. Bạn gọi Friday rồi nói lại yêu cầu nhé.')
    }
    return this.ring.filter(part => part.start + part.frame.length > endSample)
      .map(part => part.frame.slice(Math.max(0, endSample - part.start)))
  }
}
