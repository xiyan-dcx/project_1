import { expect, test, type Page } from '@playwright/test'
import { createDefaultSettings, type SettingsDraft } from '../../src/stores/settings'

async function mockSettingsRequests(page: Page, baseURL: string | undefined) {
  if (!baseURL) throw new Error('Browser tests require the configured frontend base URL')
  const frontendOrigin = new URL(baseURL).origin
  let persistedSettings = {
    ...createDefaultSettings(),
    deepseek_base_url: 'https://cloud.example.test/v1',
    deepseek_api_key: 'fixture-deepseek-secret',
    custom_api_key: 'fixture-custom-secret',
  }
  const saveRequests: SettingsDraft[] = []
  const connectionRequests: Array<{ endpoint: string; authorization: string | undefined }> = []
  let rejectNextSave = false

  // Only frontend assets pass through; every business/model request is mocked.
  await page.route('**/*', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.pathname === '/api/tasks') {
      await route.fulfill({ json: {} })
    } else if (url.pathname === '/api/config' && request.method() === 'GET') {
      await route.fulfill({ json: {
        status: 'success',
        env: {
          DEEPSEEK_BASE_URL: persistedSettings.deepseek_base_url,
          DEEPSEEK_MODEL: persistedSettings.deepseek_model,
          DEEPSEEK_API_KEY: persistedSettings.deepseek_api_key,
          QWEN_4BIT_OPENAI_BASE_URL: persistedSettings.qwen_4bit_url,
          QWEN_8BIT_OPENAI_BASE_URL: persistedSettings.qwen_8bit_url,
        },
        model: {
          selected_model: persistedSettings.selected_model,
          custom_endpoint: persistedSettings.custom_endpoint,
          custom_model_name: persistedSettings.custom_model_name,
          custom_api_key: persistedSettings.custom_api_key,
        },
      } })
    } else if (url.pathname === '/api/config' && request.method() === 'POST') {
      const payload = request.postDataJSON() as SettingsDraft
      saveRequests.push(payload)
      if (rejectNextSave) {
        rejectNextSave = false
        await route.abort('failed')
      } else {
        persistedSettings = { ...payload }
        await route.fulfill({ json: { status: 'success' } })
      }
    } else if (url.pathname.endsWith('/models')) {
      if (request.method() === 'GET') {
        connectionRequests.push({ endpoint: request.url(), authorization: request.headers().authorization })
      }
      await route.fulfill({
        json: { data: [] },
        headers: {
          'Access-Control-Allow-Origin': frontendOrigin,
          'Access-Control-Allow-Headers': 'Authorization',
          'Access-Control-Allow-Methods': 'GET, OPTIONS',
        },
      })
    } else if (url.origin === frontendOrigin && !url.pathname.startsWith('/api/')) {
      await route.continue()
    } else {
      await route.abort('blockedbyclient')
    }
  })
  return { saveRequests, connectionRequests, rejectNextSave: () => { rejectNextSave = true } }
}

test('table edits remain local until an explicit save and survive a failed save', async ({ page, baseURL }) => {
  const requests = await mockSettingsRequests(page, baseURL)
  await page.goto('/settings')
  const table = page.getByRole('table', { name: '推理模型', exact: true })
  const saveButton = page.getByRole('button', { name: '保存配置', exact: true })
  await expect(table.getByRole('row')).toHaveCount(5)
  await expect(table).not.toContainText('fixture-deepseek-secret')
  await expect(table).not.toContainText('fixture-custom-secret')
  await expect(page.getByRole('textbox')).toHaveCount(0)
  await expect(saveButton).toBeDisabled()

  await page.getByRole('button', { name: '编辑 DeepSeek', exact: true }).click()
  const editor = page.getByRole('dialog', { name: '编辑 DeepSeek', exact: true })
  await editor.getByLabel('DeepSeek Base URL', { exact: true }).fill('https://cancelled.example.test/v1')
  await editor.getByRole('button', { name: '取消', exact: true }).click()
  await expect(editor).not.toBeVisible()
  await expect(table).toContainText('https://cloud.example.test/v1')
  await expect(saveButton).toBeDisabled()
  expect(requests.saveRequests).toHaveLength(0)

  await page.getByRole('button', { name: '编辑 DeepSeek', exact: true }).click()
  await expect(editor.getByLabel('DeepSeek Base URL', { exact: true })).toHaveValue('https://cloud.example.test/v1')
  await editor.getByLabel('DeepSeek Base URL', { exact: true }).fill('https://draft.example.test/v1?api_key=invalid')
  await editor.getByRole('button', { name: '应用到草稿', exact: true }).click()
  await expect(editor.getByRole('alert')).toContainText('不能包含账号、密码、查询参数或片段')
  await editor.getByLabel('DeepSeek Base URL', { exact: true }).fill('https://draft.example.test/v1')
  await editor.getByLabel('DeepSeek 模型名称', { exact: true }).fill('draft-model')
  await editor.getByLabel('DeepSeek API Key', { exact: true }).fill('')
  await editor.getByRole('button', { name: '应用到草稿', exact: true }).click()
  await expect(editor).not.toBeVisible()
  await expect(table).toContainText('draft-model')
  await page.getByRole('radio', { name: '选用 Qwen 8-bit', exact: true }).check()
  expect(requests.saveRequests).toHaveLength(0)

  requests.rejectNextSave()
  await saveButton.click()
  await expect(page.getByRole('alert')).toContainText('草稿已保留')
  await page.getByRole('button', { name: '重试保存', exact: true }).click()
  await expect(page.getByText('配置已保存到后端。连接是否可用请单独测试。', { exact: true })).toBeVisible()
  const expectedSettings = {
    ...createDefaultSettings(),
    selected_model: 'qwen-8bit',
    deepseek_base_url: 'https://draft.example.test/v1',
    deepseek_model: 'draft-model',
    deepseek_api_key: '',
    custom_api_key: 'fixture-custom-secret',
  }
  expect(requests.saveRequests).toEqual([expectedSettings, expectedSettings])
  expect(await page.evaluate(() => JSON.stringify({ ...localStorage }))).not.toContain('fixture-custom-secret')
  await page.reload()
  await expect(table).toContainText('draft-model')
  await expect(page.getByRole('radio', { name: '选用 Qwen 8-bit', exact: true })).toBeChecked()
  await expect(saveButton).toBeDisabled()
})

test('row testing, draft restoration and narrow layout keep their boundaries', async ({ page, baseURL }) => {
  const requests = await mockSettingsRequests(page, baseURL)
  await page.goto('/settings')
  await expect(page.getByRole('table', { name: '推理模型', exact: true })).toBeVisible()
  const pageDimensions = await page.evaluate(() => ({
    documentWidth: document.documentElement.scrollWidth,
    viewportWidth: window.innerWidth,
  }))
  expect(pageDimensions.documentWidth).toBeLessThanOrEqual(pageDimensions.viewportWidth)

  await page.getByRole('button', { name: '测试 Qwen 4-bit 连接', exact: true }).click()
  await expect(page.getByText('Qwen 4-bit：', { exact: true })).toBeVisible()
  await expect(page.getByText(/\/models 请求成功/)).toBeVisible()
  expect(requests.connectionRequests).toEqual([{ endpoint: 'http://127.0.0.1:8001/v1/models', authorization: 'Bearer EMPTY' }])
  await expect(page.getByRole('radio', { name: '选用 DeepSeek', exact: true })).toBeChecked()
  expect(requests.saveRequests).toHaveLength(0)

  await page.getByRole('button', { name: '编辑 Qwen 4-bit', exact: true }).click()
  const editor = page.getByRole('dialog', { name: '编辑 Qwen 4-bit', exact: true })
  await expect(editor.getByLabel('模型名称（固定）', { exact: true })).toHaveAttribute('readonly', '')
  const editorBounds = await editor.boundingBox()
  expect(editorBounds).not.toBeNull()
  expect(editorBounds?.width).toBeLessThanOrEqual(pageDimensions.viewportWidth - 32)
  await page.keyboard.press('Escape')
  await expect(editor).not.toBeVisible()
  await page.getByRole('radio', { name: '选用 Qwen 8-bit', exact: true }).check()
  await page.getByRole('button', { name: '放弃修改', exact: true }).click()
  await page.getByRole('button', { name: '确认放弃修改', exact: true }).click()
  await expect(page.getByRole('radio', { name: '选用 DeepSeek', exact: true })).toBeChecked()
  await expect(page.getByRole('button', { name: '保存配置', exact: true })).toBeDisabled()
  expect(requests.saveRequests).toHaveLength(0)
})
