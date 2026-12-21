import type { components } from './schema'

type Types = components['schemas']
export type Scan = Types['ScanResult-Output']
export type Field = Types['Field-Output']
export type Span = Types['Span']
export type Review = Types['Review']
export type Edit = Types['Edit']

export const label = (name: string) =>
  name
    .replaceAll('_', ' ')
    .replace(/^./, (c) => c.toUpperCase())
    .replace(/\bid\b/g, 'ID')
export const id = (field: string, row?: number | null) => (row ?? 'field') + ':' + field

export async function request<T>(
  path: string,
  body: FormData | Types['ReviewRequest'],
  signal: AbortSignal,
): Promise<T> {
  const form = body instanceof FormData
  const response = await fetch(path, {
    method: 'POST',
    signal,
    headers: form
      ? {}
      : { 'Content-Type': 'application/json' },
    body: form ? body : JSON.stringify(body),
  })
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    const fallback =
      response.status >= 500
        ? `Local server error (HTTP ${response.status}). Restart DocuMind and reload the page.`
        : `Request failed (HTTP ${response.status}). Check the submitted information and try again.`
    throw new Error(error?.detail || fallback)
  }
  return response.json()
}

function csvCell(value: string | null | undefined, numeric = false) {
  const data = value ?? ''
  if (numeric && /^-?\d+(\.\d+)?$/.test(data)) return data
  const safe = /^[\s\uFEFF]*[=+\-@]|^[\t\r\n]/.test(data) ? "'" + data : data
  return '"' + safe.replaceAll('"', '""') + '"'
}

export function download(scan: Scan, review: Review, reviewed: boolean, format: 'json' | 'csv') {
  const statement = scan.document_type === 'bank_statement'
  const collection = statement ? 'transactions' : 'line_items'
  const identifier = statement ? 'account_reference' : 'invoice_id'
  const state = reviewed ? 'reviewed' : 'draft'
  const timestamp = new Date().toISOString()
  let content: string
  if (format === 'json') {
    content = JSON.stringify({ state, exported_at: timestamp, original: scan, ...review }, null, 2)
  } else {
    const keys = [...new Set(review[collection].flatMap((row) => Object.keys(row)))]
    const header = [
      'state',
      'exported_at',
      identifier,
      'currency',
      'row',
      ...keys,
      ...keys.map((k) => 'original_' + k),
      'corrections',
    ]
    const rows = review[collection].map((row, i) => {
      const original = scan[collection][i]
      const edits = review.corrections.filter((e) => e.row == null || e.row === i)
      const numeric = (key: string) =>
        original[key]?.kind === 'money' ||
        ['quantity', 'unit_price', 'amount', 'net_amount', 'discount', 'tax', 'fees'].includes(key)
      return [
        csvCell(state),
        csvCell(timestamp),
        csvCell(review.fields[identifier]),
        csvCell(review.fields.currency),
        String(i + 1),
        ...keys.map((k) => csvCell(row[k], numeric(k))),
        ...keys.map((k) => csvCell(original[k]?.value ?? original[k]?.raw, numeric(k))),
        csvCell(JSON.stringify(edits)),
      ].join(',')
    })
    content = [header.map((k) => csvCell(k)).join(','), ...rows].join('\r\n')
  }
  const url = URL.createObjectURL(
    new Blob([content], { type: format === 'csv' ? 'text/csv;charset=utf-8' : 'application/json' }),
  )
  const link = document.createElement('a')
  link.href = url
  link.download = (statement ? 'statement-' : 'invoice-') + state + '.' + format
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 0)
}

type ScanEvent = {phase: 'pending' | 'done'; scan: Scan} | {phase: 'timeout' | 'error'; detail: string}

export async function* scanEvents(body: FormData, signal: AbortSignal): AsyncGenerator<ScanEvent> {
  body.set('ai', 'auto')
  const response = await fetch('/v1/scan', {
    method: 'POST', body, signal, headers: {Accept: 'application/x-ndjson'},
  })
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    throw new Error(error?.detail || 'Unable to scan the document.')
  }
  if (!response.headers.get('content-type')?.includes('application/x-ndjson')) {
    yield {phase: 'done', scan: await response.json()}
    return
  }
  if (!response.body) throw new Error('No scan data received.')
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  try {
    while (true) {
      const {value, done} = await reader.read()
      if (done) throw new Error('Local scan interrupted.')
      buffer += value
      let end: number
      while ((end = buffer.indexOf('\n')) >= 0) {
        const event = JSON.parse(buffer.slice(0, end)) as ScanEvent
        buffer = buffer.slice(end + 1)
        yield event
        if (event.phase !== 'pending') return
      }
    }
  } finally {
    await reader.cancel().catch(() => {})
  }
}
