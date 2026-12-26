import { expect, test } from '@playwright/test'

test('routes, details and mobile navigation without real model requests', async ({ page }) => {
  const record = {
    record_id: 'fixture-one', event_id: 'fixture-event', source: 'real', suite: null, run_id: null,
    generated_at: '2026-09-17T09:00:00', primary_failed_host: '10.0.0.1',
    root_cause_category: 'service_process_failure', confidence: 'high', overall_severity: 'high',
    summary: '测试诊断摘要', diagnosis_url: '/experiments/output/event-diagnosis/fixture/event_diagnosis.json',
    report_url: null, hosts: [], capabilities: { delete: false, diagnose: false, scheduling: false },
  }
  await page.route('**/api/**', async (route) => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname === '/api/events') await route.fulfill({ json: { status: 'success', events: [record], warnings: [] } })
    else if (pathname === '/api/tasks') await route.fulfill({ json: {} })
    else if (pathname === '/api/config' && route.request().method() === 'GET') await route.fulfill({ json: { status: 'success', env: {}, model: {} } })
    else await route.abort('blockedbyclient')
  })
  await page.route('**/experiments/output/**', (route) => route.fulfill({ json: {
    llm: { llm_output: { event_diagnosis: {
      executive_summary: '测试诊断摘要', overall_severity: 'high', primary_failed_host: '10.0.0.1',
      final_diagnosis: { statement: '服务需要检查', root_cause_category: 'service_process_failure', confidence: 'high' },
      fault_propagation: [], suspected_root_causes: [],
    } } }, host_analyses: [],
  } }))
  await page.goto('/diagnosis/fixture-one')
  await expect(page.getByText('服务需要检查', { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByText('服务需要检查', { exact: true })).toBeVisible()
  const menu = page.getByRole('button', { name: '切换导航' })
  if (await menu.isVisible()) await menu.click()
  await page.getByRole('navigation', { name: '主要导航' }).getByRole('link', { name: '事件管理' }).click()
  await expect(page.getByRole('button', { name: 'fixture-event', exact: true })).toBeVisible()
  if (await menu.isVisible()) await menu.click()
  await page.getByRole('navigation', { name: '主要导航' }).getByRole('link', { name: '系统设置' }).click()
  await expect(page.getByRole('table', { name: '推理模型' })).toBeVisible()
  await page.getByRole('button', { name: '编辑 DeepSeek', exact: true }).click()
  await expect(page.getByRole('dialog', { name: '编辑 DeepSeek', exact: true }).getByLabel('DeepSeek API Key', { exact: true })).toBeVisible()
})
