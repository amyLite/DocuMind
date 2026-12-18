import { execFileSync } from 'node:child_process'
import { test, expect } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'

const fixture = (name: string) => resolve('../../tests/fixtures/synthetic', name)
test.beforeEach(async ({ page, baseURL }) => {
  await page.route('**/*', (route) => {
    if (
      route
        .request()
        .url()
        .startsWith(baseURL + '/')
    )
      return route.continue()
    return route.abort()
  })
  await page.goto('/')
})

test('a server failure offers recovery and allows retrying the same file', async ({ page }) => {
  await page.route(
    '**/v1/scan',
    (route) => route.fulfill({ status: 500, body: 'Internal Server Error' }),
    { times: 1 },
  )
  const input = page.locator('input[type=file]')
  await input.setInputFiles(fixture('conflict.pdf'))
  await expect(page.getByText(/HTTP 500.*Restart DocuMind/)).toBeVisible()
  await input.setInputFiles(fixture('conflict.pdf'))
  await expect(page.getByText('Invoice total mismatch')).toBeVisible()
})

test('select and fix the mismatch, export with evidence, reset and clear', async ({ page }) => {
  await page.locator('input[type=file]').setInputFiles(fixture('conflict.pdf'))
  await page.getByText('Invoice total mismatch').click()
  const mark = page.getByTestId('highlight')
  await expect(mark).toBeVisible()
  for (const zoom of [100, 125]) {
    if (zoom === 125) await page.getByRole('button', { name: 'Zoom in' }).click()
    const box = await mark.boundingBox(),
      canvas = await page.locator('canvas').boundingBox()
    expect((box!.y + box!.height / 2 - canvas!.y) / canvas!.height).toBeCloseTo(1 - 280 / 800, 1)
    expect((box!.x + box!.width - canvas!.x) / canvas!.width).toBeCloseTo(550 / 600, 2)
  }
  const input = page.getByLabel('Edit Total', { exact: true })
  const calculation = page.getByRole('group', { name: 'Mismatch calculation' })
  await expect(calculation).toContainText('AED 1,050.00')
  await expect(calculation).toContainText('Subtotal + tax')
  await expect(calculation).toContainText('800.00 lower')
  await expect(input).toHaveValue('1850.00')
  await page.getByRole('button', { name: 'Use calculated amount' }).click()
  await expect(input).toHaveValue('1050.00')
  await expect(page.getByText('Invoice total mismatch')).toBeVisible()
  await page.getByRole('button', { name: 'Apply' }).click()
  await expect(page.getByText(/No charge rows extracted/)).toBeVisible()
  await expect(page.getByText(/No mismatches found/)).toHaveCount(0)
  await page.getByRole('button', { name: 'Checks' }).click()
  await expect(page.locator('.check.pass')).toContainText('Invoice total')
  await page.getByRole('button', { name: 'Export' }).click()
  await page.getByRole('checkbox').check()
  const downloaded = page.waitForEvent('download')
  await page.getByText('Download JSON').click()
  const file = await downloaded
  expect(file.suggestedFilename()).toBe('invoice-reviewed.json')
  const data = JSON.parse(await readFile(await file.path(), 'utf8'))
  expect(data.status).toBe('review')
  expect(data.original.fields.total.value).toBe('1850.00')
  expect(data.fields.total).toBe('1050.00')
  expect(data.corrections[0].source).toBe('human')
  await page.getByRole('button', { name: 'Fields' }).click()
  await page.getByText('1050.00', { exact: true }).click()
  await page.getByText('Reset', { exact: true }).click()
  await expect(page.getByText('Invoice total mismatch')).toBeVisible()
  await page.getByText('Invoice total mismatch').click()
  await expect(calculation).toContainText('AED 1,050.00')
  await page.getByRole('button', { name: 'Clear session' }).click()
  await expect(page.getByText('Choose file')).toBeVisible()
  await expect(page.locator('canvas')).toHaveCount(0)
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0)
})

test('safe filenames, safe CSV, signed line edits and keyboard navigation', async ({ page }) => {
  await page.locator('input[type=file]').setInputFiles({
    name: '<img onerror=alert(1)>.pdf',
    mimeType: 'application/pdf',
    buffer: await readFile(fixture('binding.pdf')),
  })
  await expect(page.locator('.filebar img')).toHaveCount(0)
  await page
    .locator('nav')
    .getByRole('button', { name: /Line items/ })
    .click()
  await page.getByText('Hard cover', { exact: true }).click()
  await page.getByLabel('Edit Description').fill('=1+1')
  await page.keyboard.press('Enter')
  await expect(page.getByText('=1+1', { exact: true })).toBeVisible()
  await page.locator('.cellbutton').first().focus()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  await page.getByLabel('Edit Amount', { exact: true }).fill('-25.00')
  await page.getByText('Apply', { exact: true }).click()
  await expect(page.getByText('Line items subtotal mismatch')).toBeVisible()
  await page.getByRole('button', { name: 'Export' }).click()
  const downloaded = page.waitForEvent('download')
  await page.getByText('Line items CSV').click()
  const file = await downloaded
  expect(file.suggestedFilename()).toBe('invoice-draft.csv')
  const csv = await readFile(await file.path(), 'utf8')
  expect(csv.split('\r\n')).toHaveLength(3)
  expect(csv).toContain('"\'=1+1"')
  expect(csv).toContain(',-25.00,')
  expect(csv).toContain('Hard cover')
})

test('demo selects evidence on the second page at mobile width', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByText('Multiple pages', { exact: true }).click()
  await page.getByText('1050.00', { exact: true }).click()
  await expect(page.getByText('Page 2 of 2')).toBeVisible()
  await expect(page.getByTestId('highlight')).toBeVisible()
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(390)
  await page.keyboard.press('Escape')
  await page.getByLabel('Previous page').click()
  await expect(page.getByText('Page 1 of 2')).toBeVisible()
})

test('image preview URLs are revoked on clear', async ({ page, request }) => {
  test.skip(!(await (await request.get('/health/ready')).json()).rapidocr, 'OCR extra absent')
  await page.locator('input[type=file]').setInputFiles(fixture('rotated.png'))
  const image = page.getByRole('img', { name: 'Original invoice' })
  await expect(image).toBeVisible({ timeout: 55000 })
  const url = await image.getAttribute('src')
  await page.getByRole('button', { name: 'Clear session' }).click()
  await expect
    .poll(() =>
      page.evaluate(
        async (src) =>
          fetch(src!).then(
            () => false,
            () => true,
          ),
        url,
      ),
    )
    .toBe(true)
})

test('Fields shows charges and the printed due even without a separate gross total', async ({
  page,
}) => {
  const buffer = execFileSync('python', [
    '-c',
    `
from io import BytesIO
import sys
from reportlab.pdfgen.canvas import Canvas
stream = BytesIO()
pdf = Canvas(stream, pagesize=(600,800))
pdf.drawString(35,760,"Invoice ID: DEMO-42")
for y, description, amount in [
    (680,"Fee Description","Amount (AED)"),
    (650,"Tuition Fee","1,500.00"),
    (620,"Book Fee","50.00"),
    (575,"Subtotal:","AED 1,550.00"),
    (550,"VAT (0%):","AED 0.00"),
    (525,"Total Due:","AED 1,450.00"),
]:
    pdf.drawString(35,y,description)
    pdf.drawString(440,y,amount)
pdf.save()
sys.stdout.buffer.write(stream.getvalue())
`,
  ])
  await page
    .locator('input[type=file]')
    .setInputFiles({ name: 'fees.pdf', mimeType: 'application/pdf', buffer })
  const summary = page.getByRole('region', { name: 'Charges and totals' })
  await expect(summary.getByRole('button', { name: /Tuition Fee/ })).toContainText('AED 1,500.00')
  const book = summary.getByRole('button', { name: /Book Fee/ })
  await expect(book).toContainText('AED 50.00')
  await expect(summary.getByRole('button', { name: /Total due/ })).toContainText('AED 1,450.00')
  await expect(page.getByText('Charges and total due differ')).toBeVisible()
  await expect(page.getByRole('button', { name: /Total Missing/i })).toHaveCount(0)
  await book.click()
  await expect(page.getByTestId('highlight')).toBeVisible()
  await page.getByLabel('Edit Book Fee').fill('55.00')
  await page.getByText('Apply', { exact: true }).click()
  await expect(book).toContainText('AED 55.00')
  await page
    .locator('nav')
    .getByRole('button', { name: /Line items/ })
    .click()
  await expect(page.getByText('55.00', { exact: true })).toBeVisible()
  await page.getByText('55.00', { exact: true }).click()
  await page.getByText('Reset', { exact: true }).click()
  await expect(page.getByText('Charges and total due differ')).toBeVisible()
  await page.getByText('Charges and total due differ').click()
  await expect(page.getByRole('group', { name: 'Mismatch calculation' })).toHaveCount(0)
  await page.getByLabel('Edit Total due').fill('1550.00')
  await page.getByText('Apply', { exact: true }).click()
  await expect(page.getByText('Charges and total due differ')).toHaveCount(0)
  await expect(summary.getByRole('button', { name: /Total due/ })).toContainText('AED 1,550.00')
})

test('review a statement across pages, correct an amount and export signed rows', async ({
  page,
}) => {
  await page.getByText('Bank statement', { exact: true }).click()
  await expect(page.getByText('****9012', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: /Transactions 3/ }).click()
  const debits = page.getByText('-62.75', { exact: true })
  await expect(debits).toHaveCount(2)
  await debits.nth(1).click()
  await expect(page.getByText('Page 2 of 2')).toBeVisible()
  await expect(page.getByTestId('highlight')).toBeVisible()
  await page.getByLabel('Edit Amount', { exact: true }).fill('-60.00')
  await page.getByRole('button', { name: 'Apply' }).click()
  await page.getByText('Transaction 2 balance mismatch').click()
  await expect(page.getByLabel('Edit Balance', { exact: true })).toHaveValue('1874.50')
  await expect(page.getByRole('group', { name: 'Mismatch calculation' })).toContainText(
    'AED 1,877.25',
  )
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Export' }).click()
  const downloaded = page.waitForEvent('download')
  await page.getByText('Transactions CSV').click()
  const file = await downloaded
  expect(file.suggestedFilename()).toBe('statement-draft.csv')
  const csv = await readFile(await file.path(), 'utf8')
  expect(csv.split('\r\n')).toHaveLength(4)
  expect(csv).toContain(',-60.00,')
  expect(csv).toContain(',-62.75,')
  expect(csv).toContain('****9012')
  expect(csv).not.toContain('123456789012')
  await page.getByText('-60.00', { exact: true }).click()
  await page.getByText('Reset', { exact: true }).click()
  await expect(page.getByText(/No mismatches found/)).toBeVisible()
})

test('cargo checks open the affected charge and recalculate after an edit', async ({ page }) => {
  const buffer = execFileSync('python', [
    '-c',
    "import sys, runpy; sys.stdout.buffer.write(runpy.run_path('../../tests/integration/test_cargo.py')['cargo_invoice']())",
  ])
  await page
    .locator('input[type=file]')
    .setInputFiles({ name: 'cargo.pdf', mimeType: 'application/pdf', buffer })
  const checks = page.getByRole('button', { name: 'Checks', exact: true })
  await checks.click()
  await expect(page.locator('.check.fail')).toHaveCount(7)
  const calc = page.getByRole('group', { name: 'Mismatch calculation' })
  await page.getByRole('button', { name: /Line 32 · Duplicate documentation/ }).click()
  await expect(calc).toContainText('Already billed on page 1, line 12')
  await expect(calc).toContainText('AED 0.00')
  await expect(page.getByText('Page 3 of 3', { exact: true })).toBeVisible()
  await checks.click()
  await page.getByRole('button', { name: /Line 21 · Chargeable weight/ }).click()
  await expect(calc).toContainText('AED 50.00')
  await page.getByRole('button', { name: 'Use calculated amount' }).click()
  await page.getByRole('button', { name: 'Apply', exact: true }).click()
  await expect(page.getByText('1 edited')).toBeVisible()
  await checks.click()
  await page.getByRole('button', { name: /Line 21 · Billed weight/ }).click()
  await expect(calc).toContainText('20 kg')
  await expect(page.getByLabel('Edit Quantity', { exact: true })).toHaveValue('30')
  await page.getByRole('button', { name: 'Use calculated weight' }).click()
  await expect(page.getByLabel('Edit Quantity', { exact: true })).toHaveValue('20')
})

test('an uncertain label explains its evidence and reset restores the warning', async ({ page }) => {
  const buffer = execFileSync('python', [
    '-c',
    `from reportlab.pdfgen.canvas import Canvas
import sys
pdf = Canvas(sys.stdout.buffer)
for i, text in enumerate(["Invoice", "Currency: AED", "Tax 0.00", "Invoice totai 40.00"]):
    pdf.drawString(35,720-i*25,text)
pdf.save()`,
  ])
  await page.locator('input[type=file]').setInputFiles({ name: 'label.pdf', mimeType: 'application/pdf', buffer })
  await page.getByRole('button', { name: 'Checks', exact: true }).click()
  await page.getByRole('button', { name: /close spelling match/ }).click()
  await expect(page.getByTestId('highlight')).toBeVisible()
  await expect(page.getByText(/close spelling match/)).toBeVisible()
  await page.getByLabel('Edit Total', { exact: true }).fill('41.00')
  await page.getByRole('button', { name: 'Apply', exact: true }).click()
  await page.getByText('41.00', { exact: true }).click()
  await expect(page.getByText(/close spelling match/)).toHaveCount(0)
  await page.getByText('Reset', { exact: true }).click()
  await page.getByText('40.00', { exact: true }).click()
  await expect(page.getByText(/close spelling match/)).toBeVisible()
})

test('six-page cargo review links the original duplicate and applies the fuel discount', async ({ page }) => {
  const buffer = execFileSync('python', [
    '-c',
    `import sys, runpy
test = runpy.run_path('../../tests/integration/test_phase2_billing.py')
sys.stdout.buffer.write(test["cargo"](discount=test["DISCOUNT"], weight=1200, kind="Non-refrigerated"))`,
  ])
  await page.locator('input[type=file]').setInputFiles({ name: 'terms.pdf', mimeType: 'application/pdf', buffer })
  const checks = page.getByRole('button', { name: 'Checks', exact: true })
  await checks.click()
  await page.getByRole('button', { name: /Line 40 · Duplicate documentation/ }).click()
  const calc = page.getByRole('group', { name: 'Mismatch calculation' })
  await expect(calc).toContainText('page 2, line 13')
  await page.getByRole('button', { name: 'View original charge on page 2' }).click()
  await expect(page.getByText('Page 2 of 6', { exact: true })).toBeVisible()
  await expect(page.getByLabel('Edit Amount', { exact: true })).toHaveValue('320.00')
  await checks.click()
  await page.getByRole('button', { name: /Line 10 · Fuel discount/ }).click()
  await expect(calc).toContainText('AED 1,920.00')
  await expect(calc).toContainText('20% off fuel')
  await page.getByRole('button', { name: 'Use calculated amount' }).click()
  await page.getByRole('button', { name: 'Apply', exact: true }).click()
  await checks.click()
  await expect(page.locator('.check.pass').filter({ hasText: 'Line 10 · Fuel discount' })).toHaveCount(1)
})

test('schedule component corrections, cross-table evidence and included transfers', async ({ page }) => {
  const buffer = execFileSync('python', ['-c',
    "import sys; sys.path.insert(0, '../..'); from benchmarks.layout_samples import consolidated; sys.stdout.buffer.write(consolidated(right=True))",
  ])
  await page.locator('input[type=file]').setInputFiles({ name: 'ledger.pdf', mimeType: 'application/pdf', buffer })
  await expect(page.getByText('8 of 8 rows individually checked')).toBeVisible()
  const checks = page.getByRole('button', { name: 'Checks', exact: true })
  await checks.click()
  await expect(page.locator('.check.fail')).toHaveCount(9)
  await page.getByRole('button', { name: /Line H1 · Handling charge/ }).click()
  const calc = page.getByRole('group', { name: 'Mismatch calculation' })
  await expect(calc).toContainText('AED 100.00')
  await expect(page.getByLabel('Edit Handling', { exact: true })).toHaveValue('115.00')
  await page.getByRole('button', { name: 'Use calculated amount' }).click()
  await page.getByRole('button', { name: 'Apply', exact: true }).click()
  await checks.click()
  await expect(page.locator('.check.pass').filter({ hasText: 'Line H1 · Handling charge' })).toHaveCount(1)
  await page.getByRole('button', { name: /Line S2 · Transfer already included/ }).click()
  await page.getByRole('button', { name: 'View original charge on page 4' }).click()
  await expect(page.getByLabel('Edit Transfer', { exact: true })).toHaveValue('45.00')
  await page.getByRole('button', { name: 'Tables', exact: true }).click()
  const table = page.getByRole('table', { name: 'Page 5 charges' })
  await table.getByRole('button', { name: '32155501001' }).click()
  await expect(page.getByText('Page 5 of 6', { exact: true })).toBeVisible()
  await table.getByRole('button', { name: 'See p. 2' }).last().click()
  await expect(page.getByText('Page 2 of 6', { exact: true })).toBeVisible()
  await expect(page.getByTestId('highlight')).toBeVisible()
})
