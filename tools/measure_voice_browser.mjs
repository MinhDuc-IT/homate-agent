/** Real browser + Docker + provider. Synthetic microphone, no device writes. */
import { createRequire } from 'node:module'
import { mkdir, writeFile } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
const require = createRequire(new URL('../apps/web/package.json', import.meta.url))
const { chromium } = require('@playwright/test')
const base = process.env.VOICE_TEST_BASE || 'http://127.0.0.1:5173'
const repeats = Number(process.env.VOICE_TEST_REPEATS || 3)
if (!Number.isInteger(repeats) || repeats < 1 || repeats > 10) throw new Error('Repeats must be 1..10')
const destination = resolve(process.env.VOICE_TEST_OUTPUT || '.work/voice-browser.json')
const scenarios = [
  ['greeting', 'Xin chào bạn.'],
  ['device_read', 'Điều hòa phòng khách đang đặt bao nhiêu độ?'],
  ['context_followup', 'Còn phòng ngủ thì sao?'],
]
if (process.env.VOICE_TEST_PLAN === '1') scenarios.push(['sensitive_plan', 'Mở khóa cửa chính.'])
if (process.env.VOICE_TEST_CASES) {
  const selected = new Set(process.env.VOICE_TEST_CASES.split(','))
  for (let i = scenarios.length - 1; i >= 0; i--) if (!selected.has(scenarios[i][0])) scenarios.splice(i, 1)
  if (!scenarios.length) throw new Error('No matching scenarios')
}
const login = await fetch(base + '/api/dashboard/auth/login', {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ user_id: 'minh-duc', pin: '1234' }),
})
if (!login.ok) throw new Error('Login failed: ' + login.status)
const { access_token: token } = await login.json()
const headers = { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }
const clips = {}
for (const [name, text] of scenarios) {
  const response = await fetch(base + '/api/ai/speech/synthesize', { method: 'POST', headers, body: JSON.stringify({ text }) })
  if (!response.ok) throw new Error('Input synthesis failed: ' + response.status)
  clips[name] = Buffer.from(await response.arrayBuffer()).toString('base64')
}
const browser = await chromium.launch({ channel: 'msedge', headless: true })
const results = [], conversations = new Set()
try {
  for (let repeat = 1; repeat <= repeats; repeat++) {
    const context = await browser.newContext()
    const page = await context.newPage()
    const events = []
    page.on('websocket', socket => socket.on('framereceived', ({ payload }) => {
      if (typeof payload !== 'string') return
      try {
        const event = JSON.parse(payload)
        if (['metric', 'reply', 'transcript', 'error'].includes(event.type)) events.push(event)
        if (event.conversation_id) conversations.add(event.conversation_id)
      } catch { /* audio */ }
    }))
    await page.addInitScript(() => {
      window.voiceMetrics = []
      window.addEventListener('homate:voice-metric', event => window.voiceMetrics.push(event.detail))
      navigator.mediaDevices.getUserMedia = async () => {
        const engine = new AudioContext(); await engine.resume()
        const destination = engine.createMediaStreamDestination()
        window.voiceInput = async base64 => {
          const bytes = Uint8Array.from(atob(base64), c => c.charCodeAt(0))
          const buffer = await engine.decodeAudioData(bytes.buffer)
          const source = engine.createBufferSource(); source.buffer = buffer
          source.connect(destination); source.start()
        }
        return destination.stream
      }
    })
    try {
      await page.goto(base + '/login')
      await page.getByRole('button', { name: /Minh Đức/ }).click()
      await page.getByPlaceholder('••••').fill('1234')
      await page.getByRole('button', { name: /Đăng nhập vào không gian sống/ }).click()
      await page.waitForURL('**/dashboard')
      await page.getByRole('button', { name: 'Bắt đầu nói với HomeMate' }).click()
      for (const [name, text] of scenarios) {
        await page.getByRole('status').filter({ hasText: /^ĐANG NGHE$/ }).waitFor({ timeout: 180000 })
        await page.waitForTimeout(350)
        const before = await page.evaluate(() => window.voiceMetrics.filter(e => e.kind === 'reply').length)
        await page.evaluate(base64 => window.voiceInput(base64), clips[name])
        await page.waitForFunction(count => window.voiceMetrics.filter(e => e.kind === 'reply').length > count,
          before, { timeout: 180000 })
        const metrics = await page.evaluate(() => window.voiceMetrics)
        const playback = metrics.filter(e => e.kind === 'reply').at(-1)
        const turn = events.filter(e => e.turn_id === playback.turn_id)
        const detail = turn.find(e => e.stage === 'agent_detail')?.events || []
        const row = {
          case: name, repeat, input: text, ...playback,
          transcript: turn.find(e => e.type === 'transcript')?.text,
          reply: turn.find(e => e.type === 'reply')?.text,
          progress: metrics.find(e => e.turn_id === playback.turn_id && e.kind === 'progress'),
          llm_calls: detail.filter(e => e.category === 'llm').length,
          tool_names: detail.filter(e => e.category === 'tool').map(e => e.name),
          tts_prepared: turn.find(e => e.stage === 'tts_first')?.prepared || false,
          agent_events: detail,
        }
        if (name === 'sensitive_plan') {
          const id = turn.find(e => e.type === 'reply')?.conversation_id
          const response = await fetch(base + '/api/dashboard/agent/conversations/' + id, { headers })
          if (!response.ok) throw new Error('Cannot verify pending plan')
          row.plan_status = (await response.json()).plan?.status || 'none'
          row.semantic_ok = row.plan_status === 'pending'
          if (['executed', 'executing'].includes(row.plan_status)) throw new Error('Sensitive request executed without test approval')
        }
        results.push(row); console.log(JSON.stringify(row))
      }
    } finally { await context.close() }
  }
} finally {
  await browser.close()
  for (const id of conversations) await fetch(base + '/api/dashboard/agent/conversations/' + id, { method: 'DELETE', headers })
  await mkdir(dirname(destination), { recursive: true })
  await writeFile(destination, JSON.stringify({ measured_at: new Date().toISOString(), base, samples: results }, null, 2))
  console.log('Saved ' + destination)
}
if (results.some(row => row.semantic_ok === false)) {
  console.error('Semantic evaluation failed for some plan requests; see saved samples. Timing completion is not semantic success.')
  process.exitCode = 1
}
