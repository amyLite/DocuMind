import { useState } from 'react'
import { RotateCcw } from 'lucide-react'
import './benchmark.css'

// Median milliseconds measured on Apple M1. Keeping the original precision matters
// when projecting many scans (5.36 ms per invoice becomes 5.36 s per thousand).
const local = [
  { name: 'DocuMind app', invoice: 223, passport: 1989 },
  { name: 'DocuMind SDK', invoice: 5.36, passport: 1062.88 },
]
const mixes = [
  { label: 'Invoices', invoices: 1000 },
  { label: '50/50 split', invoices: 500 },
  { label: 'Passports', invoices: 0 },
]
const defaultPrice = '10.00'
const defaultInvoice = '4.3'

function duration(ms: number) {
  const seconds = Math.round(ms / 1000)
  if (seconds < 60) return (ms / 1000).toFixed(2) + ' s'
  const parts = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
  return parts.map((n, i) => n ? n + ['h', 'm', 's'][i] : '').filter(Boolean).join(' ')
}

function saved(azure: number | null, localTime: number) {
  if (azure === null) return 'Unknown'
  const difference = azure - localTime
  if (difference === 0) return 'Same time'
  return duration(Math.abs(difference)) + (difference < 0 ? ' slower' : '')
}

// Parse only non-negative fixed-point input. Never turn an empty estimate into zero.
function parse(value: string, digits: number) {
  if (!/^\d{1,5}(\.\d*)?$/.test(value)) return null
  const [whole, fraction = ''] = value.split('.')
  if (fraction.length > digits) return null
  return Number(whole + fraction.padEnd(digits, '0'))
}

export function BenchmarkComparison() {
  const [invoices, setInvoices] = useState(1000)
  const [price, setPrice] = useState(defaultPrice)
  const [invoice, setInvoice] = useState(defaultInvoice)
  const [passport, setPassport] = useState('')
  const passports = 1000 - invoices
  const cents = parse(price, 2)
  const fee = cents === null ? 'Unknown' : '$' + (cents / 100).toFixed(2)
  const invoiceMs = parse(invoice, 3)
  const passportMs = parse(passport, 3)
  const missing = (invoices > 0 && !invoiceMs) || (passports > 0 && !passportMs)
  const custom = (passports > 0 && !!passportMs) ||
    (invoices > 0 && invoice !== defaultInvoice) || price !== defaultPrice
  const azure = missing ? null : invoices * (invoiceMs ?? 0) + passports * (passportMs ?? 0)
  const projections = local.map((row) => ({
    name: row.name,
    time: Math.round(row.invoice * invoices + row.passport * passports),
  }))
  const scale = Math.max(azure ?? 0, ...projections.map((row) => row.time))

  return (
    <div className="benchmark">
      <table aria-label="Time and API fee per single-page document">
        <thead>
          <tr>
            <th scope="col">Per document</th>
            <th scope="col">Digital invoice</th>
            <th scope="col">Scanned passport</th>
            <th scope="col">API fee</th>
          </tr>
        </thead>
        <tbody>
          {local.map((row) => (
            <tr key={row.name}>
              <th scope="row">{row.name}</th>
              <td data-label="Digital invoice">{row.invoice} ms</td>
              <td data-label="Scanned passport">{(row.passport / 1000).toFixed(2)} s</td>
              <td data-label="API fee">$0.00</td>
            </tr>
          ))}
          <tr>
            <th scope="row">Azure</th>
            <td data-label="Digital invoice">4.3 ± 0.2 s</td>
            <td data-label="Scanned passport">Unverified</td>
            <td data-label="API fee">$0.01</td>
          </tr>
        </tbody>
      </table>
      <p className="bench-caption">
        DocuMind times are local medians with a warmed-up SDK for the Python measurements.
        The Azure invoice average comes from a separate
        2025 Businessware Technologies study using different invoices. The reference fee assumes
        $10 per 1,000 pages for Azure’s prebuilt invoice and ID models.
      </p>

      <div className="batch-head">
        <h3>1,000 documents</h3>
        <div className="batch-mix" role="group" aria-label="Document mix">
          {mixes.map((mix) => (
            <button key={mix.label} aria-pressed={invoices === mix.invoices}
              onClick={() => setInvoices(mix.invoices)}>{mix.label}</button>
          ))}
        </div>
      </div>
      <p className="batch-description">
        {invoices === 500 ? '500 digital invoices and 500 scanned passports'
          : invoices ? '1,000 digital invoices' : '1,000 scanned passports'}
        {' · '}One page each, processed sequentially
      </p>
      {passports > 0 && (
        <label className="passport-estimate">
          <span>Azure passport time (seconds per page)
            <small>Enter your own estimate to compare times. No verified average is available.</small>
          </span>
          <input type="text" inputMode="decimal" value={passport} placeholder="Seconds"
            aria-label="Azure passport time in seconds" aria-invalid={!!passport && !passportMs}
            onChange={(e) => setPassport(e.target.value)} />
        </label>
      )}
      <div aria-live="polite" aria-atomic="true">
        <table className="projection" aria-label="Projected time and API fees for 1,000 documents">
          <thead>
            <tr>
              <th scope="col">Provider</th>
              <th scope="col">Total time</th>
              <th scope="col">Time saved</th>
              <th scope="col">API fees</th>
              <th scope="col">Fees avoided</th>
            </tr>
          </thead>
          <tbody>
            {[{ name: 'Azure', time: azure }, ...projections].map(({ name, time }) => {
              const baseline = name === 'Azure'
              return (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  <td data-label="Total time">
                    <span className="batch-time">
                      {time === null ? 'Unknown' : duration(time)}
                      {time !== null && (
                        <span className="batch-track" aria-hidden="true">
                          <span style={{ width: time / scale * 100 + '%' }} />
                        </span>
                      )}
                    </span>
                  </td>
                  <td data-label="Time saved" className={
                    time !== null && azure !== null && time < azure ? 'saving' : undefined
                  }>{baseline || time === null ? '—' : saved(azure, time)}</td>
                  <td data-label="API fees">{baseline ? fee : '$0.00'}</td>
                  <td data-label="Fees avoided" className={!baseline && cents ? 'saving' : undefined}>
                    {baseline ? '—' : fee}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <details className="bench-settings">
        <summary>Adjust Azure assumptions</summary>
        <div>
          <label>
            Invoice time (seconds)
            <input inputMode="decimal" value={invoice} aria-invalid={!invoiceMs}
              onChange={(e) => setInvoice(e.target.value)} />
          </label>
          <label>
            USD per 1,000 pages
            <input inputMode="decimal" value={price} aria-invalid={cents === null}
              onChange={(e) => setPrice(e.target.value)} />
          </label>
          <button onClick={() => {
            setInvoice(defaultInvoice)
            setPassport('')
            setPrice(defaultPrice)
          }}><RotateCcw /> Reset</button>
        </div>
      </details>
      {(!invoiceMs || (passport && !passportMs) || cents === null) && (
        <p className="bench-error" role="alert">
          Enter positive seconds with up to three decimal places and a nonnegative USD rate
          with up to two. Use at most five digits before the decimal point.
        </p>
      )}
      <p className="bench-caption">
        {custom && <strong>Using custom assumptions. </strong>}
        Savings compare each DocuMind option separately with Azure. API fees exclude local
        hardware, electricity, operations, discounts and free tiers. Your Azure rate may vary by region.
      </p>
      <details className="bench-method">
        <summary>How we measured and calculated savings</summary>
        <p>
          On 22 December 2026, we timed synthetic one-page PDFs on an Apple M1 with Qwen off.
          The app measured file selection to review fields appearing in Chrome, with 10 runs
          per document type. The SDK reused a scanner after warm-up for 50 invoice and 10
          passport runs. Invoices used native text. RapidOCR read two simulated passport layouts.
        </p>
        <p>
          Each batch sums document counts multiplied by per-document times before rounding.
          We used 223 ms and 1,989 ms for the app, and 5.36 ms and 1,062.88 ms for the SDK.
          The default Azure invoice projection uses 4.3 seconds. No documents were sent to Azure.
          Parallel processing and human review can change elapsed time.
        </p>
        <p>
          Time saved equals Azure time minus local time. Each one-page document incurs one
          page charge at the selected Azure rate. DocuMind has no per-page API fee.
          These estimates do not compare extraction accuracy.
        </p>
      </details>
    </div>
  )
}
