import { test, expect } from '@playwright/test'

for (const role of ['admin', 'member'] as const) test(`LLM settings ${role}`, async ({ page }) => {
  // Isolated UI fixture: no real login, database write or provider call.
  let preferences = { source: 'environment', provider: 'openai', model: 'gpt-4o-mini', key_configured: false,
    environment: { provider: 'openai', model: 'gpt-4o-mini', key_configured: true } }
  const writes: Record<string, unknown>[] = []
  const user = { id: 'fixture-user', home_id: 'fixture-home', name: 'Test member', initial: 'T', role }
  const home = { id: 'fixture-home', name: 'Test home', timezone: 'Asia/Ho_Chi_Minh', rooms: [], members: [user], simulation_scene: null }
  await page.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname
    let body: unknown = {}
    if (path.endsWith('/auth/refresh')) body = { user, access_token: 'isolated-ui-fixture', expires_in: 900 }
    else if (path.endsWith('/home')) body = home
    else if (path.endsWith('/homes')) body = [{ ...home, active: true }]
    else if (path.endsWith('/llm/preferences')) {
      if (route.request().method() === 'PUT') {
        const value = route.request().postDataJSON() as Record<string, unknown>
        writes.push(value)
        preferences = { ...preferences, source: String(value.source), provider: String(value.provider), model: String(value.model), key_configured: !!value.api_key && !value.remove_key }
      }
      body = preferences
    } else if (path.endsWith('/llm/test')) body = { ok: true, message: 'Kết nối model thành công.' }
    else if (path.endsWith('/speech/preferences')) body = { provider: 'local', voice: 'Kore', style: 'friendly', contextual: true, key_configured: false }
    else if (path.endsWith('/notifications')) body = { items: [], unread: 0 }
    else if (['/devices', '/users', '/hitl-policies'].some(suffix => path.endsWith(suffix))) body = []
    else if (path.endsWith('/settings')) body = { hitl_timeout_seconds: 60, command_log_enabled: true, command_log_retention_days: 7 }
    await route.fulfill({ json: body })
  })
  await page.routeWebSocket('**/ws**', () => {})
  await page.goto('/settings?tab=speech')
  const panel = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Model AI của nhà' }) })
  await expect(panel).toBeVisible()
  if (role === 'member') {
    await expect(panel.getByLabel('Nguồn cấu hình')).toBeDisabled()
    await expect(panel.getByRole('button', { name: 'Lưu cấu hình LLM' })).toHaveCount(0)
    return
  }
  await panel.getByLabel('Nguồn cấu hình').selectOption('home')
  await panel.getByLabel('Dịch vụ LLM').selectOption('openrouter')
  await expect(panel.getByLabel('Tên model')).toHaveValue('openai/gpt-4o-mini')
  await panel.getByPlaceholder('Nhập key mới').fill('ui-fixture-private-key')
  await expect(panel.getByPlaceholder('Nhập key mới')).toHaveAttribute('type', 'password')
  await panel.getByRole('button', { name: 'Lưu cấu hình LLM' }).click()
  await expect(panel.getByRole('status')).toHaveText('Đã lưu cấu hình LLM cho nhà.')
  await expect(panel.getByPlaceholder('Nhập key mới')).toHaveValue('')
  expect(writes[0]).toMatchObject({ source: 'home', provider: 'openrouter', api_key: 'ui-fixture-private-key' })
  await panel.getByRole('button', { name: 'Kiểm tra kết nối' }).click()
  await expect(panel.getByRole('status')).toHaveText('Kết nối model thành công.')
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain('ui-fixture-private-key')
})
