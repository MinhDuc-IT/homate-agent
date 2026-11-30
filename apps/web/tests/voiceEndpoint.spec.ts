import { test, expect } from '@playwright/test'
import { VoiceEndpoint, pcm16 } from '../src/utils/voiceEndpoint'

const silent = () => new Float32Array(320)
const speech = () => new Float32Array(320).fill(.12)

test('endpoint ignores silence, retains onset and allows pauses inside a sentence', () => {
  const events: string[] = []
  const detector = new VoiceEndpoint(kind => events.push(kind))
  for (let i = 0; i < 80; i++) detector.push(silent())
  expect(events).toEqual([])
  for (let i = 0; i < 15; i++) detector.push(speech())
  for (let i = 0; i < 20; i++) detector.push(silent())
  expect(events).not.toContain('end')
  for (let i = 0; i < 10; i++) detector.push(speech())
  for (let i = 0; i < 45; i++) detector.push(silent())
  expect(events.filter(kind => kind === 'start')).toHaveLength(1)
  expect(events.at(-1)).toBe('end')
  expect(events.filter(kind => kind === 'audio').length).toBeGreaterThan(80)
})

test('short spoken replies survive endpointing but brief spikes are discarded', () => {
  const events: string[] = []
  const detector = new VoiceEndpoint(kind => events.push(kind))
  for (let i = 0; i < 3; i++) detector.push(speech())
  for (let i = 0; i < 45; i++) detector.push(silent())
  expect(events.at(-1)).toBe('discard')
  events.length = 0
  for (let i = 0; i < 8; i++) detector.push(speech())
  for (let i = 0; i < 45; i++) detector.push(silent())
  expect(events.at(-1)).toBe('end')
})

test('PCM conversion clamps amplitude and encodes little endian', () => {
  const result = new DataView(pcm16(new Float32Array([-2, 0, 2])))
  expect([0, 2, 4].map(offset => result.getInt16(offset, true))).toEqual([-32768, 0, 32767])
})

test('a long uninterrupted utterance is discarded instead of executing a truncated command', () => {
  const events: string[] = []
  const detector = new VoiceEndpoint(kind => events.push(kind))
  for (let i = 0; i < 2250; i++) detector.push(speech())
  expect(events.at(-1)).toBe('limit')
  expect(events).not.toContain('end')
})

test('playback uses sustained onset and preserves the new utterance when playback stops', () => {
  const events: string[] = []
  const detector = new VoiceEndpoint(kind => events.push(kind))
  detector.setPlayback(true)
  for (let i = 0; i < 8; i++) detector.push(speech())
  expect(events).toEqual([])
  for (let i = 0; i < 4; i++) detector.push(speech())
  expect(events[0]).toBe('start')
  detector.setPlayback(false)
  for (let i = 0; i < 45; i++) detector.push(silent())
  expect(events.at(-1)).toBe('end')
  expect(events.filter(e => e === 'start')).toHaveLength(1)
})

test('endpoint waits through a 600ms pause and sends after 700ms silence', () => {
  const events: string[] = []
  let voicedFrames = 0
  const detector = new VoiceEndpoint(kind => events.push(kind), () => voicedFrames++)
  for (let i = 0; i < 25; i++) detector.push(speech())
  for (let i = 0; i < 30; i++) detector.push(silent())
  expect(events).not.toContain('end')
  for (let i = 0; i < 10; i++) detector.push(speech())
  for (let i = 0; i < 35; i++) detector.push(silent())
  expect(events.at(-1)).toBe('end')
  expect(voicedFrames).toBe(35)
})
