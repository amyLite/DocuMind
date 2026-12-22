import { execFileSync } from 'node:child_process'
import { test, expect, type Page } from '@playwright/test'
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

test('scan controls follow the selected type and the whole upload area opens the picker', async ({ page }) => {
  const types = page.getByRole('group', { name: 'Document type' })
  const settings = page.getByRole('button', { name: 'Scan settings' })
  await types.getByRole('radio', { name: 'Invoice' }).check()
  await expect(page.locator('.samples')).not.toContainText('Bank statement')
  await expect(page.locator('.samples button')).toHaveCount(3)
  await settings.click()
  await page.getByLabel('Date format').selectOption('en-GB')
  await page.getByLabel(/Use local Qwen/).check()
  await page.getByRole('button', { name: 'Done' }).click()
  await types.getByRole('radio', { name: 'Bank statement' }).check()
  await expect(page.locator('.samples button')).toHaveCount(1)
  await settings.click()
  await expect(page.getByLabel('Date format')).toHaveValue('en-GB')
  await expect(page.getByLabel(/Use local Qwen/)).toHaveCount(0)
  await page.keyboard.press('Escape')
  await types.getByRole('radio', { name: 'Passport' }).check()
  await expect(settings).toHaveCount(0)
  await expect(page.locator('.samples button')).toHaveCount(0)
  await page.getByRole('button', { name: 'Help' }).click()
  await expect(page.getByRole('dialog', { name: 'Help' })).toBeVisible()
  await page.getByText('Got it').click()
  const picker = page.waitForEvent('filechooser')
  await page.locator('.drop').click({ position: { x: 35, y: 35 } })
  await picker
})

test('mobile document types fit in two rows and corrections stay in view', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const choices = page.getByRole('group', { name: 'Document type' }).locator('label')
  await expect(choices).toHaveCount(4)
  const tops = await choices.evaluateAll((labels) => labels.map((el) => el.getBoundingClientRect().top))
  expect(new Set(tops).size).toBe(2)
  await page.getByText('Total mismatch', { exact: true }).click()
  await page.getByText('Invoice total mismatch').click()
  await expect(page.getByRole('button', { name: 'Apply', exact: true })).toBeInViewport({ ratio: 1 })
  await expect(page.getByTestId('highlight')).toBeInViewport()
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

test('Total due shows a reversible suggestion even without a separate gross total', async ({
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
  const due = summary.getByRole('button', { name: /Total due/ })
  const notice = page.getByText('Total due mismatch', { exact: true })
  await expect(due).toContainText('AED 1,450.00')
  await expect(due).toContainText('Mismatch')
  await expect(notice).toBeVisible()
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
  await notice.click()
  const calculation = page.getByRole('group', { name: 'Mismatch calculation' })
  await expect(calculation).toContainText('AED 1,550.00')
  await expect(calculation).toContainText('100.00 higher')
  await expect(calculation).toContainText('before any unlisted payment or credit')
  const input = page.getByLabel('Edit Total due')
  await expect(input).toHaveValue('1450.00')
  await calculation.getByRole('button', { name: 'Use calculated amount' }).click()
  await expect(input).toHaveValue('1550.00')
  await expect(due).toContainText('AED 1,450.00')
  await page.getByText('Apply', { exact: true }).click()
  await expect(notice).toHaveCount(0)
  await expect(due).toContainText('AED 1,550.00')
  await expect(due).not.toContainText('Mismatch')
  await due.click()
  await page.getByText('Reset', { exact: true }).click()
  await expect(due).toContainText('AED 1,450.00')
  await expect(due).toContainText('Mismatch')
  await due.click()
  await expect(calculation).toContainText('AED 1,550.00')
})

test('review a statement across pages, correct an amount and export signed rows', async ({
  page,
}) => {
  await page.getByRole('button', { name: /Bank statement Check balances/ }).click()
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

test('shipment terms open the correct amount when local AI is enabled', async ({ page }) => {
  const buffer = execFileSync('python', ['-c',
    "import sys; sys.path.insert(0, '../..'); from benchmarks.shipment_samples import shipment_invoice; sys.stdout.buffer.write(shipment_invoice())",
  ])
  await page.getByRole('button', { name: 'Scan settings', exact: true }).click()
  await page.getByRole('checkbox', { name: /local Qwen/ }).check()
  await page.getByRole('button', { name: 'Done' }).click()
  await page.locator('input[type=file]').setInputFiles({ name: 'shipments.pdf', mimeType: 'application/pdf', buffer })
  await expect(page.getByText('8 of 8 rows individually checked')).toBeVisible()
  await page.getByRole('button', { name: 'Checks', exact: true }).click()
  await expect(page.getByText(/Qwen was enabled/)).toBeVisible()
  await page.locator('.check.fail').filter({ hasText: 'Line R2 · Storage allowance' }).click()
  await expect(page.getByRole('group', { name: 'Mismatch calculation' })).toContainText('USD 42.00')
  await expect(page.getByLabel('Edit Amount', { exact: true })).toHaveValue('70.00')
  await page.getByRole('button', { name: 'Use calculated amount' }).click()
  await page.getByRole('button', { name: 'Apply', exact: true }).click()
  await page.getByRole('button', { name: 'Checks', exact: true }).click()
  await expect(page.locator('.check.pass').filter({ hasText: 'Line R2' })).toHaveCount(1)
})

test('lot evidence and local versus corrected balance survive a draft edit', async ({page}) => {
  const buffer = execFileSync('python', ['-c',
    'import sys; from benchmarks.billing_samples import invoice; sys.stdout.buffer.write(invoice())'],
    {cwd: resolve('../..')})
  await page.locator('input[type=file]').setInputFiles({name: 'test.pdf', mimeType: 'application/pdf', buffer})
  await expect(page.getByLabel('Recalculated payable')).toContainText('USD 700.00')
  await expect(page.getByLabel('Recalculated payable')).toContainText('overstated by USD 104.00')
  await page.getByRole('button',{name:'Line items',exact:false}).first().click()
  const freight=page.locator('[data-field="freight"] .cellbutton').first()
  await freight.focus()
  await expect(page.getByRole('group', {name: 'Mismatch calculation'})).toContainText('USD 220.00')
  await freight.press('Enter')
  const calc=page.getByRole('group',{name:'Mismatch calculation'})
  await expect(calc).toContainText('USD 220.00')
  await calc.getByText('Bill kg · Page 2').click()
  await expect(page.getByTestId('highlight')).toBeVisible()
  await calc.getByText('Contract · Page 6').click()
  await calc.getByText('Use calculated amount').click()
  await page.getByRole('button',{name:'Apply',exact:true}).click()
  await expect(freight).toContainText('220.00')
  await freight.click()
  await page.getByText('Reset',{exact:true}).click()
  await expect(freight).toContainText('240.00')
  const timings = await page.evaluate(() =>
    ['review-ready', 'review-render'].map(name => performance.getEntriesByName(name)[0]?.duration),
  )
  expect(timings.every(ms => ms >= 0)).toBe(true)
  test.info().annotations.push({type: 'review timings (ms)', description: JSON.stringify(timings)})
})

test('a coverage gap alone does not rescan an invoice with Qwen enabled', async ({page}) => {
  await page.getByRole('button', {name: 'Scan settings', exact: true}).click()
  await page.getByLabel(/Use local Qwen/).check()
  await page.getByText('Done').click()
  let count = 0
  page.on('request', request => { if (request.url().endsWith('/v1/scan')) count++ })
  await page.locator('input[type=file]').setInputFiles(fixture('conflict.pdf'))
  await expect(page.getByText('Invoice total mismatch')).toBeVisible()
  await expect(page.getByRole('button', {name:'Export'})).toBeEnabled()
  expect(count).toBe(1)
})

// Delay only the final NDJSON record. Keep the actual upload, eligibility
// decision and preliminary response intact.
async function holdFinalRecord(page: Page) {
  await page.evaluate(() => {
    const original = window.fetch
    window.fetch = async (...args) => {
      const response = await original(...args)
      if (!response.headers.get('content-type')?.includes('application/x-ndjson')) return response
      const delayed = response.body!.pipeThrough(new TextDecoderStream()).pipeThrough(
        new TransformStream<string, string>({
          async transform(chunk, controller) {
            for (const line of chunk.split(/(?<=\n)/)) {
              if (line.startsWith('{"phase":"done"')) await new Promise(resolve => setTimeout(resolve, 7000))
              controller.enqueue(line)
            }
          },
        }),
      ).pipeThrough(new TextEncoderStream())
      return new Response(delayed, { headers: response.headers })
    }
  })
}

function eligibleInvoice() {
  const buffer = execFileSync('python', ['-c',
    'import sys; from benchmarks.layout_samples import grid; ' +
    'sys.stdout.buffer.write(grid(("Work narrative","Qty","Rate","Extended billing"),' +
    '(("Valve","2","10.00","20.00"),("Bolt","5","20.00","100.00")),total="130.00"))'],
    {cwd: resolve('../..')})
  return {name: 'unclear.pdf', mimeType: 'application/pdf', buffer}
}

test('editing preliminary results prevents a late AI replacement', async ({page}) => {
  await page.getByRole('button', {name: 'Scan settings',exact:true}).click()
  await page.getByLabel(/Use local Qwen/).check()
  await page.getByText('Done').click()
  await holdFinalRecord(page)
  await page.locator('input[type=file]').setInputFiles(eligibleInvoice())
  await expect(page.getByText(/Preliminary results ·/)).toBeVisible()
  await expect(page.getByRole('button', {name:'Export'})).toBeDisabled()
  await page.getByText('Invoice total mismatch').click()
  await page.getByLabel('Edit Total', {exact:true}).fill('120.00')
  await expect(page.getByText(/stopped for your edit/)).toBeVisible()
  await page.getByRole('button', {name:'Apply',exact:true}).click()
  await expect(page.getByText('Invoice total mismatch')).toHaveCount(0)
})

test('a slow optional scan times out with the original checks still visible', async ({ page }) => {
  await page.getByRole('button', { name: 'Scan settings', exact: true }).click()
  await page.getByLabel(/Use local Qwen/).check()
  await page.getByText('Done').click()
  let count = 0
  page.on('request', request => { if (request.url().endsWith('/v1/scan')) count++ })
  await holdFinalRecord(page)
  await page.locator('input[type=file]').setInputFiles(eligibleInvoice())
  await expect(page.getByText(/Preliminary results ·/)).toBeVisible()
  await expect(page.getByText(/Local check timed out/)).toBeVisible({ timeout: 8000 })
  await expect(page.getByText('Invoice total mismatch')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Export' })).toBeEnabled()
  expect(count).toBe(1)
})

test('agreement review separates multiplication from charge and total', async ({page}) => {
  const buffer = execFileSync('python', ['-c',
    'import sys; from benchmarks.unseen_samples import invoice; sys.stdout.buffer.write(invoice("consulting"))'],
    {cwd: resolve('../..')})
  await page.locator('input[type=file]').setInputFiles({name:'service.pdf', mimeType:'application/pdf',buffer})
  await expect(page.getByLabel('Recalculated invoice total')).toContainText('USD 380.00')
  await page.getByRole('button',{name:'Checks', exact:true}).click()
  await expect(page.getByText('Arithmetic · 3/3 tested · 0 failed · 0 unresolved')).toBeVisible()
  const mismatch = page.locator('.check.fail').filter({hasText:'Billing condition 1'})
  await mismatch.focus()
  await mismatch.press('Enter')
  const calc = page.getByRole('group',{name:'Mismatch calculation'})
  await expect(calc).toContainText('USD 160.00')
  await calc.getByText('Contract · Page 1').click()
  await expect(page.getByTestId('highlight')).toBeVisible()
  await calc.getByText('Use calculated amount').click()
  await page.getByRole('button',{name:'Apply',exact:true}).click()
  await expect(page.getByLabel('Recalculated invoice total')).toHaveCount(0)
})

test('clearing a pending check keeps the next invoice separate', async ({page}) => {
  await page.getByRole('button', {name: 'Scan settings', exact:true}).click()
  await page.getByLabel(/Use local Qwen/).check()
  await page.getByText('Done').click()
  await holdFinalRecord(page)
  await page.locator('input[type=file]').setInputFiles(eligibleInvoice())
  await expect(page.getByText(/Preliminary results ·/)).toBeVisible()
  await page.getByRole('button', {name: 'Clear session'}).click()
  await page.getByRole('button', {name: 'Scan settings', exact:true}).click()
  await page.getByLabel(/Use local Qwen/).uncheck()
  await page.getByText('Done').click()
  await page.locator('input[type=file]').setInputFiles(fixture('conflict.pdf'))
  await page.getByText('Invoice total mismatch').click()
  await expect(page.getByLabel('Edit Total', { exact:true })).toHaveValue('1850.00')
  await expect(page.getByRole('button', {name:'Export'})).toBeEnabled()
})

for (const [source, title, amount, evidence] of [
  ['invoice', 'Line L1 · Multiplication', 'USD 240.00', /Charge detail · Page 1/i],
  ['rollup', 'Sheet 1 · Carried subtotal', 'USD 120.00', /Section subtotal · Page 1/i],
] as const) {
  test(`review the original evidence for ${title}`, async ({ page }) => {
    const buffer = execFileSync('python', ['-c',
      `import sys; from benchmarks.progressive_samples import ${source}; sys.stdout.buffer.write(${source}())`],
      { cwd: resolve('../..') })
    await page.locator('input[type=file]').setInputFiles({ name: 'charges.pdf', mimeType: 'application/pdf', buffer })
    const checks = page.getByRole('button', { name: 'Checks', exact: true })
    await checks.click()
    const mismatch = page.locator('.check.fail').filter({ hasText: title })
    await mismatch.click()
    const calc = page.getByRole('group', { name: 'Mismatch calculation' })
    await expect(calc).toContainText(amount)
    await calc.getByRole('button', { name: evidence }).click()
    await expect(page.getByTestId('highlight')).toBeVisible()
    await calc.getByText('Show printed amount').click()
    await calc.getByText('Use calculated amount').click()
    await page.getByRole('button', { name: 'Apply', exact: true }).click()
    await checks.click()
    await expect(page.locator('.check.pass').filter({ hasText: title })).toBeVisible()
  })
}

function identityPage(image = false) {
  return execFileSync('python', ['-c',
    'import sys; from benchmarks.passport_samples import passport,image_sample; sys.stdout.buffer.write(' +
    (image ? 'image_sample()' : 'passport(number="0001234AC")') + ')'], { cwd: resolve('../..') })
}

test('warn about outdated passport support only for an older server', async ({ page }) => {
  await page.route('**/health/ready', (route) => route.fulfill({ json: { rapidocr: true } }))
  await page.reload()
  await expect(page.getByRole('status')).toContainText('predates passport support')
  await expect(page.getByRole('radio', { name: 'Passport' })).toHaveCount(0)
  await page.route('**/health/ready', (route) =>
    route.fulfill({ json: { rapidocr: true, document_types: ['invoice'] } }),
  )
  await page.reload()
  await expect(page.getByRole('radio', { name: 'Invoice' })).toHaveCount(1)
  await expect(page.getByText(/predates passport support/)).toHaveCount(0)
})

test('passport auto detection, original evidence, protected exports and reset', async ({ page }) => {
  const auto = page.getByRole('radio', { name: 'Auto-detect' })
  await expect(auto).toBeChecked()
  await page.locator('input[type=file]').setInputFiles({
    name: 'private.pdf', mimeType: 'application/pdf', buffer: identityPage(),
  })
  await expect(page.getByRole('heading', { name: /Review passport/ })).toBeVisible()
  await expect(page.getByText('private.pdf')).toHaveCount(0)
  await expect(page.getByText('Line items')).toHaveCount(0)
  const checks = page.getByRole('button', { name: /^Checks/ })
  await checks.click()
  await page.getByText('Passport number matches MRZ').click()
  await page.getByRole('button', { name: 'MRZ · 0001234AB' }).click()
  await expect(page.getByTestId('highlight')).toBeVisible()
  const input = page.getByLabel('Edit Passport number')
  await input.fill('0001234AB')
  await page.getByRole('button', { name: 'Apply' }).click()
  await expect(page.getByText('Mismatch', { exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: 'Reset' }).click()
  await expect(input).toHaveValue('0001234AC')
  await page.getByRole('button', { name: 'Export' }).click()
  const redacted = page.waitForEvent('download')
  await page.getByText('Download redacted JSON').click()
  const safe = await readFile(await (await redacted).path(), 'utf8')
  expect(JSON.parse(safe).redacted).toBe(true)
  expect(safe).not.toMatch(/0001234|NORA|1990|RIVER|P<UTO/)
  await page.getByRole('button', { name: 'Export' }).click()
  await page.getByLabel(/Include personal data/).check()
  const full = page.waitForEvent('download')
  await page.getByText('Download full JSON').click()
  expect(await readFile(await (await full).path(), 'utf8')).toContain('0001234AC')
  await page.getByLabel('Clear session').click()
  await expect(auto).toBeChecked()
  await expect(page.getByText(/NORA/)).toHaveCount(0)
})

test('passport selection on mobile rejects a conflicting file and allows deliberate retry', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const auto = page.getByRole('radio', { name: 'Auto-detect' })
  await page.getByRole('radio', { name: 'Passport' }).check()
  await page.locator('input[type=file]').setInputFiles(fixture('conflict.pdf'))
  await expect(page.getByRole('alert')).toContainText('conflicts')
  await page.getByRole('radio', { name: 'Invoice' }).check()
  await page.getByRole('button', { name: 'Retry this file' }).click()
  await expect(page.getByText('Invoice total mismatch')).toBeVisible()
  await page.getByLabel('Clear session').click()
  await expect(auto).toBeChecked()
  await page.getByRole('radio', { name: 'Passport' }).check()
  const bytes = [...identityPage()]
  await page.locator('.drop').evaluate((el, data) => {
    const files = new DataTransfer()
    files.items.add(new File([new Uint8Array(data)], 'sample.pdf', {type: 'application/pdf'}))
    el.dispatchEvent(new DragEvent('drop', { dataTransfer: files, bubbles: true, cancelable: true }))
  }, bytes)
  await page.getByRole('button', { name: /^Checks/ }).click()
  await expect(page.getByText('Combined check digit')).toBeVisible()
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(390)
})

test('passport image reaches review through the offline OCR worker', async ({ page, request }) => {
  test.skip(!(await (await request.get('/health/ready')).json()).rapidocr, 'OCR extra absent')
  const buffer = identityPage(true)
  for (let i = 0; i < 4; i++) {
    const start = Date.now()
    await page.locator('input[type=file]').setInputFiles({name: 'scan.png', mimeType: 'image/png', buffer})
    await expect(page.getByText('0001234AB', {exact:true})).toBeVisible({timeout: 25000})
    await expect(page.getByRole('img', {name:'Original passport'})).toBeVisible()
    console.log('Passport image review ms', Date.now() - start)
    await page.getByLabel('Clear session').click()
  }
})

test('review, edit and redact both sides of a matched passport', async ({ page }) => {
  const buffer = execFileSync('python', ['-c',
    'import sys; from benchmarks.passport_samples import passport; ' +
    'sys.stdout.buffer.write(passport(extra_pages=("Passport No. 0001234AB\\nName of Mother: JUNE LANE\\nAddress\\n10 SAMPLE WAY\\nPIN: 001234, COVE\\nFile No. F0071234",)))',
  ], { cwd: resolve('../..') })
  await page.locator('input[type=file]').setInputFiles({
    name: 'test.pdf', mimeType: 'application/pdf', buffer,
  })
  await expect(page.getByText('Page 1 of 2')).toBeVisible()
  await page.getByRole('button', { name: 'Back', exact: true }).click()
  await expect(page.getByText('Page 2 of 2')).toBeVisible()
  await expect(page.getByText('JUNE LANE')).toBeVisible()
  await page.getByRole('button', { name: /^Address/ }).click()
  await expect(page.getByTestId('highlight')).toHaveCount(2)
  await page.getByLabel('Edit Address').fill('NEW ROAD\nTEST TOWN')
  await page.getByRole('button', { name: 'Apply' }).click()
  await expect(page.getByText('Edited', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Previous page' }).click()
  await expect(page.getByText('Personal details')).toBeVisible()
  await page.getByRole('button', { name: /^Checks/ }).click()
  await page.getByText('Passport number matches on both pages').click()
  await expect(page.getByText('Page 2 of 2')).toBeVisible()
  await page.getByLabel('Edit Back passport number').fill('0001234AA')
  await page.getByRole('button', { name: 'Apply' }).click()
  await expect(page.getByRole('alert')).toContainText('front and back differ')
  await page.getByRole('button', { name: 'Reset' }).click()
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.getByRole('button', { name: 'Export' }).click()
  const download = page.waitForEvent('download')
  await page.getByText('Download redacted JSON').click()
  const redacted = await readFile(await (await download).path(), 'utf8')
  expect(JSON.parse(redacted).fields_present).toContain('address')
  expect(redacted).not.toMatch(/0001234|JUNE|LANE|SAMPLE WAY|NEW ROAD|001234|F0071234/)
  await page.getByLabel('Clear session').click()
  await expect(page.getByText('JUNE LANE')).toHaveCount(0)
})
