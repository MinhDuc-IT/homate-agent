import { test, expect } from '@playwright/test'

test('admin saves home TTS settings without echoing key and previews contextual audio', async ({ page }) => {
  let preferences = { provider: 'local', voice: 'Kore', style: 'friendly', contextual: true, key_configured: false }
  await page.route('**/api/dashboard/speech/preferences', async route => {
    if (route.request().method() === 'PUT') {
      const body = route.request().postDataJSON()
      expect(body.api_key).toBe('test-preview-key')
      preferences = { provider: body.provider, voice: body.voice, style: body.style,
        contextual: body.contextual, key_configured: true }
    }
    await route.fulfill({ json: preferences })
  })
  await page.route('**/api/dashboard/speech/preview', async route => {
    const body = route.request().postDataJSON()
    expect(body.context).toBe('error')
    expect(body.text).toContain('mất kết nối')
    // Valid 24 kHz mono WAV with 10 ms silence; no provider call.
    const wav = Buffer.alloc(44 + 480)
    wav.write('RIFF'); wav.writeUInt32LE(wav.length - 8, 4); wav.write('WAVEfmt ', 8)
    wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22)
    wav.writeUInt32LE(24000, 24); wav.writeUInt32LE(48000, 28); wav.writeUInt16LE(2, 32)
    wav.writeUInt16LE(16, 34); wav.write('data', 36); wav.writeUInt32LE(480, 40)
    await route.fulfill({ contentType: 'audio/wav', body: wav })
  })
  await page.goto('/login')
  await page.getByRole('button', { name: /Minh Đức/ }).click()
  await page.getByPlaceholder('••••').fill('1234')
  await page.getByRole('button', { name: /Đăng nhập vào không gian sống/ }).click()
  await expect(page).toHaveURL(/dashboard/)
  await page.goto('/settings?tab=speech')
  await expect(page.getByRole('heading', { name: /Nghe thử TTS/ })).toBeVisible()
  await page.getByLabel('Dịch vụ').selectOption('gemini')
  await page.getByLabel(/API key Gemini/).fill('test-preview-key')
  await expect(page.getByRole('button', { name: 'Tạo giọng đọc / kiểm tra kết nối' })).toBeDisabled()
  await page.getByRole('button', { name: 'Lưu cấu hình' }).click()
  await expect(page.getByLabel(/API key Gemini/)).toHaveValue('')
  await page.getByRole('combobox', { name: /Ngữ cảnh/ }).selectOption('error')
  await page.getByRole('button', { name: 'Tạo giọng đọc / kiểm tra kết nối' }).click()
  await expect(page.locator('audio')).toHaveAttribute('src', /^blob:/)
  await expect(page.getByRole('status').filter({ hasText: 'Audio đã sẵn sàng' })).toContainText('giọng nói AI')
})

test('member can view home speech preferences but cannot edit or preview', async ({ page }) => {
  await page.route('**/api/dashboard/speech/preferences', async route => {
    expect(route.request().method()).toBe('GET')
    await route.fulfill({ json: { provider: 'gemini', voice: 'Kore', style: 'calm', contextual: true, key_configured: true } })
  })
  await page.goto('/login')
  await page.getByRole('button', { name: /Vinh/ }).click()
  await page.getByPlaceholder('••••').fill('1234')
  await page.getByRole('button', { name: /Đăng nhập vào không gian sống/ }).click()
  await expect(page).toHaveURL(/dashboard/)
  await page.goto('/settings?tab=speech')
  await expect(page.getByText('Bạn đang xem cấu hình giọng nói của nhà.', { exact: false })).toBeVisible()
  await expect(page.getByLabel('Dịch vụ')).toBeDisabled()
  await expect(page.getByLabel('Dịch vụ')).toHaveValue('gemini')
  await expect(page.getByLabel(/API key Gemini/)).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Lưu cấu hình' })).toBeDisabled()
  await expect(page.getByRole('button', { name: 'Tạo giọng đọc / kiểm tra kết nối' })).toBeDisabled()
})
