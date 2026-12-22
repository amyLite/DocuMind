import { useMemo, useState, useRef, useEffect } from 'react'
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  Download,
  FileJson,
  FileSpreadsheet,
  FileText,
  Pencil,
  RotateCcw,
  X,
} from 'lucide-react'
import {
  download,
  id,
  label,
  request,
  type Edit,
  type Field,
  type Review,
  type Scan,
  type Span,
} from './data'
import { Tables } from './Tables'
import { Preview } from './Preview'

type Cell = { key: string; row?: number; original: Field | null; value: string | null }
const required = ['invoice_id', 'supplier', 'issue_date', 'currency', 'total']
const summaryKeys = [
  'subtotal',
  'discount',
  'fees',
  'net_amount',
  'tax',
  'total',
  'amount_paid',
  'balance_due',
]
const summaryLabels: Record<string, string> = {
  balance_due: 'Total due',
  total: 'Gross total',
  net_amount: 'Net amount',
}
// Group decimal strings without passing invoice amounts through a floating-point number.
function displayAmount(value: string, currency?: string | null) {
  const [whole, fraction] = value.split('.')
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return (currency ? currency + ' ' : '') + grouped + (fraction ? '.' + fraction : '')
}
const names: Record<string, string> = {
  invoice_sum: 'Invoice total',
  items_sum: 'Line items subtotal',
  page_subtotals_sum: 'Combined shipment subtotals',
  payment_balance: 'Payment balance',
  calculated_balance: 'Total due',
  net_sum: 'Net amount',
}
const cargoChecks: Record<string, string> = {
  amount: 'Line amount',
  components: 'Component sum',
  register_weight: 'Register weight',
  lane_rate: 'Contract freight rate',
  handling: 'Handling charge',
  storage: 'Storage charge',
  transfer: 'Transfer fee',
  included_transfer: 'Transfer already included',
  billable_limit: 'Billable hours',
  credit_memo: 'Credit memo',
  service_rate: 'Service rate',
  bill_kg: 'Billed weight',
  freight: 'Freight',
  fuel: 'Fuel',
  registered_weight: 'Registered weight',
  handling_charge: 'Piece handling',
  storage_charge: 'Storage allowance and cap',
  carriage_rate: 'Departure rate',
  fuel_rate: 'Fuel rate',
  screening_rate: 'Screening rate',
  screening_charge: 'Screening charge and minimum',
  carriage_charge: 'Carriage calculation',
  documentation_charge: 'Documentation charge',
  fuel_charge: 'Fuel calculation',
  chargeable_weight: 'Chargeable weight',
  po_rate: 'PO rate',
  fuel_discount: 'Fuel discount',
  billing_terms: 'Unverified billing terms',
  duplicate_documentation: 'Duplicate documentation',
  service_credit: 'Service credit',
  quantity: 'Billed weight',
  unit_price: 'Billed rate',
}
function checkName(check: string, items: Scan['line_items']) {
  if (check === 'corrected_payable') return 'Recalculated payable'
  const product = /^item_(\d+)_amount__product$/.exec(check)
  if (product) {
    const row = items[Number(product[1]) - 1]
    const reference = row?.id?.value ?? row?.line_number?.value ?? product[1]
    return `Line ${reference} · Multiplication`
  }
  const condition = /^item_(\d+)_amount__condition_(\d+)$/.exec(check)
  if (condition) return `Item ${condition[1]} · Billing condition ${condition[2]}`
  if (check.includes('__')) {
    const [field, rule] = check.split('__')
    return label(field) + ' · ' + label(rule)
  }
  const sheet = /^summary_(\d+)_amount$/.exec(check)
  if (sheet) return `Sheet ${sheet[1]} · Carried subtotal`
  const match = /^item_(\d+)_(.+)$/.exec(check)
  if (match) {
    const row = items[Number(match[1]) - 1]
    const origin = row?.air_waybill ?? row?.memo
    if (origin && cargoChecks[match[2]]) {
      const line = row.line_number?.value ?? match[1]
      return `Page ${origin.page} · Line ${line} · ${cargoChecks[match[2]]}`
    }
  }
  return names[check] ?? label(check)
}
const checkTarget = (check: string, items: Scan['line_items']): string => {
  if (check === 'corrected_payable') return id('balance_due')
  if (check.includes('__')) {
    const field = check.split('__')[0]
    const row = /^item_(\d+)_(.+)$/.exec(field)
    return row ? id(row[2], Number(row[1]) - 1) : id(field)
  }
  const retry = /^ocr_(.+)_retry$/.exec(check)
  if (retry) {
    const row = /^item_(\d+)_amount$/.exec(retry[1])
    return row ? id('amount', Number(row[1]) - 1) : id(retry[1])
  }
  if (check === 'closing_balance' || check === 'transaction_count') return id(check)
  const transaction = /^transaction_(\d+)_balance$/.exec(check)
  if (transaction) return id('balance', Number(transaction[1]) - 1)
  if (check === 'settlement_terms') return id(items.some((row) => row.shipment) ? 'terms_settlement' : 'tariff_settlement')
  if (check === 'tariff_rebate') return id('discount')
  if (check === 'advance_receipt') return id('amount_paid')
  if (/^(shipment_.+_subtotal|summary_.+_amount|adjustment_.+|tax)$/.test(check)) return id(check)
  if (/^schedule_.+_amount$/.test(check)) return id(check)
  if (/^page_\d+_subtotal$/.test(check)) return id(check)
  const item = /^item_(\d+)_/.exec(check)
  if (item) {
    const index = Number(item[1]) - 1
    const component = /^item_\d+_(handling|storage|transfer|freight|fuel|bill_kg)$/.exec(check)
    if (component) return id(component[1], index)
    if (check.endsWith('_quantity')) return id('quantity', index)
    if (check.endsWith('_unit_price')) return id('unit_price', index)
    const net = check.endsWith('_amount') && 'net_amount' in (items[index] ?? {})
    return id(net ? 'net_amount' : 'amount', index)
  }
  return id(
    (
      {
        items_sum: 'subtotal',
        page_subtotals_sum: 'subtotal',
        payment_balance: 'balance_due',
        calculated_balance: 'balance_due',
        net_sum: 'net_amount',
      } as Record<string, string>
    )[check] ?? 'total',
  )
}
const values = (row: Scan['fields']) =>
  Object.fromEntries(Object.entries(row).map(([k, v]) => [k, v?.value ?? null]))

export function Workspace({ file, scan, ai, phase, clear, onEdit }: {
  file: File; scan: Scan; ai: boolean; phase: string; clear: () => void; onEdit: () => void
}) {
  const pending = phase === 'pending'
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      if (!performance.getEntriesByName('first-review-data').length) return
      performance.measure('review-render', 'first-review-data')
      performance.measure('review-ready', 'scan-start')
      performance.clearMarks('first-review-data')
      performance.clearMarks('scan-start')
    })
    return () => cancelAnimationFrame(frame)
  }, [])
  const target = (check: string) => checkTarget(check, scan.line_items)
  const statement = scan.document_type === 'bank_statement'
  const kind = statement ? 'statement' : 'invoice'
  const rowTab = statement ? 'Transactions' : 'Line items'
  const collection = statement ? 'transactions' : 'line_items'
  const rows = scan[collection]
  const [review, setReview] = useState<Review>({
    fields: values(scan.fields),
    line_items: scan.line_items.map(values),
    transactions: scan.transactions.map(values),
    checks: scan.checks,
    coverage: scan.coverage,
    review_reasons: scan.review_reasons,
    corrections: [],
    status: 'review',
  })
  const [tableSpan, setTableSpan] = useState<Span>()
  const [tab, setTab] = useState('Fields')
  const [selected, setSelected] = useState('')
  const [candidate, setCandidate] = useState(-1)
  const [input, setInput] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [reviewed, setReviewed] = useState(false)
  const [menu, setMenu] = useState(false)
  const abort = useRef(new AbortController())
  const exportBox = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (!exportBox.current?.contains(e.target as Node)) setMenu(false)
    }
    document.addEventListener('click', close)
    return () => {
      abort.current.abort()
      document.removeEventListener('click', close)
    }
  }, [])
  const edits: Edit[] = review.corrections.map(({ field, row, value }) => ({ field, row, value }))
  const payable = review.checks.find((c) => c.id === 'corrected_payable')
  const correctedTotal = review.checks.find(c => c.id === 'corrected_total')
  const failures = review.checks.filter((c) => c.outcome === 'fail' && c !== payable && c !== correctedTotal)
  const unresolvedConditions = review.checks.filter(c => c.id.startsWith('condition_') && c.outcome === 'unknown').length
  const [focusPreview, setFocusPreview] = useState('')
  const [operand, setOperand] = useState<Span>()
  const gaps = new Set(review.checks.filter((c) => c.outcome === 'unknown' && c.id.includes('__')).map(c => target(c.id)))
  const cells: Cell[] = []
  const rowCells: Cell[][] = rows.map(() => [])
  const failedTargets = new Set(failures.map((c) => target(c.id)))
  const edited = new Set(edits.map((e) => id(e.field, e.row)))
  const warnings = new Set(scan.warnings)
  const uncertain = new Set(
    [...scan.warnings, ...scan.review_reasons].flatMap((code) => {
      const match = /^ocr_(.+)_(?:retry_\w+|unresolved)$/.exec(code)
      return match ? [match[1]] : []
    }),
  )
  const add = (source: Scan['fields'], normalized: Review['fields'], row?: number) => {
    for (const [key, original] of Object.entries(source)) {
      if (!statement && row == null && !original && !required.includes(key)) continue
      const cell = { key, original, value: normalized[key], row }
      cells.push(cell)
      if (row != null) rowCells[row].push(cell)
    }
  }
  add(scan.fields, review.fields)
  rows.forEach((row, i) => add(row, review[collection][i], i))
  const dueOnly =
    !scan.fields.total && review.fields.total == null && review.fields.balance_due != null
  const balanceGap = review.review_reasons.includes('unexplained_balance_difference')
  const noGross = (c: Cell) => dueOnly && c.row == null && c.key === 'total'
  const charges = cells.filter((c) => c.row != null && c.key === 'amount')
  const showSummary = !statement && (charges.length > 0 || dueOnly)
  const summary = showSummary
    ? summaryKeys.flatMap((key) =>
        cells.filter((c) => c.row == null && c.key === key && !noGross(c)),
      )
    : []
  const keyOf = (c: Cell) => id(c.key, c.row)
  const byId = new Map(cells.map((c) => [keyOf(c), c]))
  const advisory = (c: Cell) => {
    const field = c.row == null ? c.key : `item_${c.row + 1}_${c.key}`
    if (edited.has(keyOf(c))) return ''
    if (warnings.has(`approximate_${field}_label`))
      return 'The printed label is a close spelling match. Verify the highlighted amount.'
    if (uncertain.has(field))
      return 'OCR could not confirm this reading. Check the source or upload a clearer scan.'
    return ''
  }
  const problem = (c: Cell) => {
    if (noGross(c)) return ''
    if (failedTargets.has(keyOf(c))) return 'Mismatch'
    if (gaps.has(keyOf(c)) || advisory(c) || (balanceGap && c.key === 'balance_due')) return 'Check'
    if (c.value != null) return ''
    if (c.original?.candidates.length) return 'Conflict'
    return c.original ? 'Unclear' : 'Missing'
  }
  const flagged = cells.filter(problem)
  const fields = cells
    .filter((c) => c.row == null && !summary.includes(c))
    .sort((a, b) => Number(!!problem(b)) - Number(!!problem(a)))
  const active = byId.get(selected)
  const evidence = active?.original
  const spans = useMemo<Span[]>(
    () =>
      !evidence
        ? []
        : candidate >= 0 && evidence.candidates[candidate]
          ? [evidence.candidates[candidate]]
          : [evidence, ...evidence.additional_spans],
    [evidence, candidate, selected],
  )
  const select = (cell: Cell, inSummary = false) => {
    if (saving) return
    setTab(cell.row == null || inSummary ? 'Fields' : rowTab)
    setOperand(undefined)
    setSelected(keyOf(cell))
    setInput(cell.value ?? '')
    setCandidate(-1)
    setError('')
    requestAnimationFrame(() =>
      document.getElementById('cell-' + keyOf(cell))?.scrollIntoView({ block: 'nearest' }),
    )
  }
  async function change(cell: Cell, reset = false) {
    onEdit()
    const next = edits.filter((e) => id(e.field, e.row) !== keyOf(cell))
    if (!reset) next.push({ field: cell.key, row: cell.row, value: input.trim() })
    setSaving(true)
    setError('')
    try {
      const updated = await request<Review>(
        '/v1/validate',
        { result: scan, edits: next },
        abort.current.signal,
      )
      setReview(updated)
      setReviewed(false)
      setSelected('')
      setCandidate(-1)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaving(false)
    }
  }
  function renderCell(c: Cell, inSummary = false) {
    const key = keyOf(c)
    const open = selected === key
    const reason = problem(c)
    const candidates = open ? failures.filter(f => f.calculation && target(f.id) === key) : []
    const failed = candidates.find(f => !f.id.endsWith('__product')) ?? candidates[0]
    const calculation = failed?.calculation
    const evidenceLinks = open && failed?.id.includes('__')
      ? billingEvidence(scan, c, failed.id, review) : []
    const carried = failed?.id.match(/^summary_(\d+)_amount$/)
    if (carried && calculation?.basis === 'Printed section subtotal on page ' + carried[1]) {
      const source = scan.fields['page_' + carried[1] + '_subtotal']
      if (source) evidenceLinks.push(['Section subtotal', source])
    }
    const transfer = failed?.id.endsWith('_included_transfer')
    const reference = transfer || failed?.id.endsWith('_duplicate_documentation')
      ? calculation?.basis.match(/Already billed on page (\d+), line ([\w-]+)/)
      : null
    const billedAwb = calculation?.basis.match(/for AWB (\d{11})\b/)?.[1]
    const original = reference && c.row != null
      ? cells.find((cell) => {
          if (cell.row == null || cell.key !== (transfer ? 'transfer' : 'amount') || cell.original?.page !== Number(reference[1])) return false
          const row = review.line_items[cell.row]
          return (row.line_number || String(cell.row + 1)) === reference[2] &&
            row.air_waybill?.replace(/[- ]/g, '') === (billedAwb ?? review.line_items[c.row!].air_waybill?.replace(/[- ]/g, ''))
        })
      : undefined
    const weight = ['quantity', 'bill_kg'].includes(c.key) && c.row != null && rows[c.row].air_waybill
    const metric =
      c.key === 'transaction_count'
        ? 'count'
        : weight
          ? 'weight'
          : c.key === 'unit_price'
            ? 'rate'
            : 'amount'
    const changed = edited.has(key)
    const source = c.original
    const current = open ? spans[0] : undefined
    const protectedField = ['tax_included', 'discount_included', 'account_reference'].includes(
      c.key,
    )
    const title =
      inSummary && c.row != null
        ? (review.line_items[c.row].description ?? review.line_items[c.row].line_number ?? 'Item ' + (c.row + 1))
        : inSummary || noGross(c)
          ? (summaryLabels[c.key] ?? label(c.key))
          : label(c.key)
    const currency =
      source?.currency && source.currency !== scan.fields.currency?.value
        ? source.currency
        : review.fields.currency
    const shown = noGross(c)
      ? 'Not listed separately'
      : inSummary && c.value != null
        ? displayAmount(c.value, currency)
        : (c.value ?? '—')
    return (
      <div
        className={'cell' + (open ? ' open' : '')}
        key={key}
        id={'cell-' + key}
        data-field={c.key}
      >
        <button
          className="cellbutton"
          aria-expanded={open}
          disabled={saving}
          onFocus={() => {
            // Chrome can focus a control without :focus-visible after a pointer interaction.
            // Preview the evidence without replacing an edit still in progress.
            if (!open && failedTargets.has(key) && (!active || input === (active.value ?? ''))
              && failures.some(f => f.id.includes('__') && target(f.id) === key)) {
              setFocusPreview(key)
              select(c, inSummary)
            }
          }}
          onBlur={() => { setFocusPreview('') }}
          onClick={event => {
            if (focusPreview === key) {
              event.currentTarget.closest('.cell')?.querySelector('input')?.focus()
              setFocusPreview('')
              return
            }
            if (open) setSelected('')
            else select(c, inSummary)
          }}
          onKeyDown={(e) => {
            if (!['ArrowUp', 'ArrowDown'].includes(e.key)) return
            e.preventDefault()
            const buttons = Array.from(document.querySelectorAll<HTMLButtonElement>('.cellbutton'))
            const next = buttons[buttons.indexOf(e.currentTarget) + (e.key === 'ArrowUp' ? -1 : 1)]
            next?.focus()
          }}
        >
          <span>
            {title}
            {reason && <small className="issue">{reason}</small>}
            {changed && <small className="edited">Edited</small>}
          </span>
          <strong>{shown}</strong>
          {!protectedField && <Pencil size={14} />}
        </button>
        {open && (
          <form
            onSubmit={(e) => {
              e.preventDefault()
              void change(c)
            }}
          >
            {current ? (
              <div className="source">
                Page {current.page} · {current.source} · “{current.raw}”
              </div>
            ) : (
              <div className="source">
                No source value found.{!protectedField && ' Enter it from the document.'}
              </div>
            )}
            {advisory(c) && <div className="source">{advisory(c)}</div>}
            {source?.value == null && !!source?.candidates.length && (
              <div className="source">
                Multiple readings found. Select a source below to compare before applying an edit.
              </div>
            )}
            {gaps.has(key) && <p>Check the source reference, period, units and contract. Evidence is incomplete.</p>}
            {c.key.startsWith('condition_') && review.line_items.map((item, index) => {
              const service = item.description?.toLowerCase().split(' ')[0]
              const row = byId.get(id('amount', index))
              if (!service || !row || !review.fields[c.key]?.toLowerCase().includes(service)) return null
              return <button key={index} type="button" onClick={() => select(row)}>View item {index + 1} · {item.description}</button>
            })}
            {calculation && (
              <div className="calculation" role="group" aria-label="Mismatch calculation">
                <div>
                  <span>Calculated {failed?.id.endsWith('__group') ? 'group total' : metric}</span>
                  <strong>
                    {displayAmount(
                      calculation.expected,
                      metric === 'amount' || metric === 'rate' ? currency : null,
                    )}
                    {weight ? ' kg' : metric === 'rate' ? '/kg' : ''}
                  </strong>
                </div>
                <div className="calculation-detail">
                  <span>{calculation.basis}</span>
                  <span>
                    {displayAmount(calculation.difference.replace(/^-/, ''))}{' '}
                    {calculation.difference.startsWith('-') ? 'lower' : 'higher'}
                  </span>
                </div>
                {evidenceLinks.map(([name, span]) => (
                  <button key={name} type="button" onClick={() => setOperand(span)}>
                    {name} · Page {span.page}
                  </button>
                ))}
                {operand && <button type="button" onClick={() => setOperand(undefined)}>Show printed amount</button>}
                {original && (
                  <button type="button" onClick={() => select(original)}>
                    View original charge on page {original.original?.page}
                  </button>
                )}
                {!failed?.id.endsWith('__group') && <button
                  type="button"
                  disabled={saving || input === calculation.expected}
                  onClick={() => {
                    onEdit()
                    setInput(calculation.expected)
                    setError('')
                  }}
                >
                  Use calculated {metric}
                </button>}
              </div>
            )}
            {balanceGap && c.row == null && c.key === 'balance_due' && (
              <div className="source">
                Check for an unlisted payment or credit before changing the amount due.
              </div>
            )}
            {!!source?.candidates.length && (
              <div className="candidates">
                {[source, ...source.candidates].map((s, i) => (
                  <button
                    type="button"
                    key={i}
                    onClick={() => {
                      setCandidate(i - 1)
                      onEdit()
                      setInput(s.raw)
                    }}
                  >
                    {s.raw} · p{s.page}
                  </button>
                ))}
              </div>
            )}
            {!protectedField && (
              <>
                <input
                  aria-label={'Edit ' + title}
                  value={input}
                  placeholder={
                    c.key.endsWith('_date') || c.key.startsWith('period_')
                      ? 'YYYY-MM-DD'
                      : 'Enter a value'
                  }
                  maxLength={512}
                  required
                  onChange={(e) => { onEdit(); setInput(e.target.value) }}
                  autoFocus={focusPreview !== key}
                />
                {error && <p role="alert">{error}</p>}
                <div className="actions">
                  {changed && (
                    <button type="button" disabled={saving} onClick={() => change(c, true)}>
                      <RotateCcw /> Reset
                    </button>
                  )}
                  <div className="spacer" />
                  <button type="button" onClick={() => setSelected('')} disabled={saving}>
                    Cancel
                  </button>
                  <button
                    className="primary"
                    disabled={saving || !input.trim() || input.trim() === c.value}
                  >
                    {saving ? 'Checking…' : 'Apply'}
                  </button>
                </div>
              </>
            )}
          </form>
        )}
      </div>
    )
  }
  const coverage = review.coverage
  const issue = failures[0]
  const first =
    (issue && byId.get(target(issue.id))) ||
    (balanceGap && cells.find((c) => c.key === 'balance_due' && c.row == null)) ||
    flagged[0]
  return (
    <main
      className="workspace"
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          setSelected('')
          setMenu(false)
        }
      }}
    >
      <div className="filebar">
        <FileText />
        <strong title={file.name}>{file.name}</strong>
        <div className="spacer" />
        <button onClick={clear} aria-label="Clear session">
          <X /> Clear
        </button>
        <div className="export" ref={exportBox}>
          <button
            className="primary"
            disabled={pending || saving || (!!active && input !== (active.value ?? ''))}
            onClick={() => {
              setSelected('')
              setMenu(!menu)
            }}
            aria-expanded={menu}
          >
            <Download /> Export <ChevronDown />
          </button>
          {menu && (
            <div className="popover">
              <strong>{reviewed ? 'Reviewed export' : 'Draft export'}</strong>
              <p>Machine status stays in review. JSON includes the original scan and all edits.</p>
              <label>
                <input
                  type="checkbox"
                  checked={reviewed}
                  onChange={(e) => setReviewed(e.target.checked)}
                />{' '}
                I reviewed this {kind}
              </label>
              <button
                onClick={() => {
                  download(scan, review, reviewed, 'json')
                  setMenu(false)
                }}
              >
                <FileJson /> Download JSON
              </button>
              <button
                disabled={!rows.length}
                onClick={() => {
                  download(scan, review, reviewed, 'csv')
                  setMenu(false)
                }}
              >
                <FileSpreadsheet /> {rows.length ? rowTab + ' CSV' : 'No rows for CSV'}
              </button>
            </div>
          )}
        </div>
      </div>
      <div className="split">
        <Preview file={file} scan={scan} spans={tab === 'Tables' && tableSpan ? [tableSpan] : active && operand ? [operand] : spans} />
        <section className="inspector" aria-label={'Review ' + kind}>
          <h2>
            Review {kind} <small>{edits.length ? edits.length + ' edited' : 'Draft'}</small>
          </h2>
          {pending && <div className="coverage" role="status">Preliminary results · Checking locally. Editing stops the optional check.</div>}
          {phase === 'timeout' && <div className="coverage partial" role="status">Local check timed out. Review the preliminary results.</div>}
          {phase === 'unavailable' && <div className="coverage partial" role="status">Local check unavailable. Review the preliminary results.</div>}
          {phase === 'cancelled' && <div className="coverage partial" role="status">Local check stopped for your edit.</div>}
          {first ? (
            <button className="notice" onClick={() => select(first)}>
              <AlertTriangle />
              <span>
                <strong>
                  {issue
                    ? checkName(issue.id, scan.line_items) + ' mismatch'
                    : balanceGap
                      ? 'Charges and total due differ'
                      : problem(first) + ' ' + label(first.key).toLowerCase()}
                </strong>
                <span className="notice-hint">
                  {issue?.id === 'invoice_sum'
                    ? 'Check the gross total against the subtotal, adjustments and tax.'
                    : balanceGap && first.key === 'balance_due'
                      ? 'Check for a payment, credit or adjustment.'
                      : 'Select to inspect the source and correct the value.'}
                </span>
              </span>
              {flagged.length > 1 && <span className="count">{flagged.length} flagged</span>}
              <ChevronRight className="inspect-arrow" />
            </button>
          ) : coverage?.gaps.length ? (
            <button className="notice" onClick={() => setTab('Checks')}>
              <AlertTriangle />{coverage.gaps[0]}
            </button>
          ) : statement && review.review_reasons.some((r) => r !== 'uncalibrated_policy') ? (
            <button className="notice" onClick={() => setTab('Checks')}>
              <AlertTriangle /> Check statement details before exporting.
            </button>
          ) : (
            <div className="notice good">
              <CheckCircle2 />
              {review.checks.some((c) => c.outcome === 'unknown')
                ? 'Some checks need more evidence.'
                : 'No mismatches found.'}{' '}
              Review before exporting.
            </div>
          )}
          {coverage && (
            <div className={coverage.gaps.length ? 'coverage partial' : 'coverage'}>
              {coverage.charge_rows === 0 ? 'No charge rows extracted' :
                `${coverage.checked_rows} of ${coverage.charge_rows} rows individually checked`}
              {unresolvedConditions > 0 && ` · ${unresolvedConditions} billing condition${unresolvedConditions === 1 ? '' : 's'} unresolved`}
              {coverage.gaps.length > 0 && ' · Incomplete coverage'}
            </div>
          )}
          <nav>
            {['Fields', rowTab, 'Checks', ...(scan.tables?.length ? ['Tables'] : [])].map((name) => (
              <button
                key={name}
                disabled={saving}
                aria-pressed={tab === name}
                onClick={() => {
                  setTab(name)
                  setSelected('')
                }}
              >
                {name}
                {name === rowTab && <small>{rows.length}</small>}
              </button>
            ))}
          </nav>
          <div className="listing" key={tab}>
            {tab === 'Fields' && (
              <>
                {showSummary && (
                  <section className="charges" aria-label="Charges and totals">
                    <h3>Charges and totals</h3>
                    {charges.slice(0, 4).map((c) => renderCell(c, true))}
                    {charges.length > 4 && (
                      <button
                        className="more-items"
                        onClick={() => {
                          setSelected('')
                          setTab('Line items')
                        }}
                      >
                        View all {charges.length} line items
                      </button>
                    )}
                    {summary.map((c) => renderCell(c, true))}
                    {correctedTotal?.calculation && <aside className="calculation" aria-label="Recalculated invoice total">
                      <div>Recalculated invoice total <strong>{displayAmount(correctedTotal.calculation.expected, review.fields.currency)}</strong></div>
                      <span>{correctedTotal.calculation.basis}</span>
                    </aside>}
                    {payable && <aside className="calculation" aria-label="Recalculated payable">
                      {payable.outcome === 'unknown' ? 'Recalculated payable pending evidence' :
                        payable.calculation ? <>
                          <div>Recalculated payable <strong>{displayAmount(payable.calculation.expected, review.fields.currency)}</strong></div>
                          <span>{payable.calculation.basis}</span>
                          <span>Balance {payable.calculation.difference.startsWith('-') ? 'overstated' : 'understated'} by {displayAmount(payable.calculation.difference.replace(/^-/, ''), review.fields.currency)}</span>
                        </> : 'Recalculated payable matches the balance'}
                    </aside>}
                  </section>
                )}
                {statement && <h3>Account and balances</h3>}
                {showSummary && <h3>Invoice details</h3>}
                {fields.map((c) => renderCell(c))}
              </>
            )}
            {tab === rowTab && statement && rows.length > 0 && (
              <p>Printed order · Debits are negative and credits are positive.</p>
            )}
            {tab === rowTab &&
              (!rows.length ? (
                <p>No {rowTab.toLowerCase()} detected.</p>
              ) : (
                rows.map((_, i) => (
                  <section key={i}>
                    <h3>
                      {statement ? 'Transaction' : 'Item'} {i + 1}
                    </h3>
                    {rowCells[i].map((c) => renderCell(c))}
                  </section>
                ))
              ))}
            {tab === 'Tables' && (
              <Tables scan={scan} highlight={setTableSpan} selected={tableSpan} />
            )}
            {tab === 'Checks' && (
              <>
                {ai && phase === 'done' && !statement && scan.timings_ms?.local_ai == null && (
                  <p>Qwen was enabled. No eligible column or billing term needed it.</p>
                )}
                {warnings.has('local_ai_mapped_column') && (
                  <p>Local Qwen helped interpret table headings. DocuMind checked the mapping against printed rows.</p>
                )}
                {warnings.has('local_ai_mapped_condition') && (
                  <p>Local Qwen identified an allowance. DocuMind verified its scope, units and rate.</p>
                )}
                {warnings.has('local_ai_mapped_tariff') && (
                  <p>Local Qwen identified a tariff clause. DocuMind verified the printed terms before calculating charges.</p>
                )}
                {scan.storage_proposal && (
                  <p>
                    Local Qwen helped read the original storage terms. DocuMind verified{' '}
                    {scan.storage_proposal.free_days} free days, a daily rate of{' '}
                    {scan.storage_proposal.daily_rate} and a cap of {scan.storage_proposal.cap}.
                  </p>
                )}
                {coverage?.gaps.map((gap) => <p key={gap}>{gap}</p>)}
                {review.checks.some(c => c.id.includes('__')) && <CheckCounts review={review} />}
                {[...review.checks.filter(c => c !== payable && c !== correctedTotal)]
                  .sort((a, b) => Number(b.outcome === 'fail') - Number(a.outcome === 'fail'))
                  .map((c) => {
                    const link = byId.get(target(c.id))
                    return (
                      <button
                        key={c.id}
                        className={'check ' + c.outcome}
                        onClick={() => link && select(link)}
                      >
                        {c.outcome === 'pass' ? (
                          <Check />
                        ) : c.outcome === 'fail' ? (
                          <AlertTriangle />
                        ) : (
                          <CircleHelp />
                        )}
                        {checkName(c.id, scan.line_items)}
                        <strong>{label(c.outcome)}</strong>
                      </button>
                    )
                  })}
                <h3>Review reasons</h3>
                {scan.warnings.filter((w) => w.endsWith('_no_readable_text')).map((w) => (
                  <p key={w}>OCR found no readable text in the scanned area on page {w.split('_')[1]}. Upload a clearer scan.</p>
                ))}
                {cells.filter((c) => advisory(c)).map((c) => (
                  <button className="check unknown" key={keyOf(c)} onClick={() => select(c)}>
                    <CircleHelp />{label(c.key)} · {advisory(c)}
                  </button>
                ))}
                {review.review_reasons.map((r) => (
                  <p key={r}>
                    {r === 'uncalibrated_policy'
                      ? 'Automatic acceptance is disabled.'
                      : r === 'missing_total' && dueOnly
                        ? 'Total due is available. No separate gross total was found.'
                        : r === 'unexplained_balance_difference'
                          ? 'The calculated charges differ from the amount due. Verify any payments or credits.'
                          : label(r)}
                  </p>
                ))}
              </>
            )}
          </div>
        </section>
      </div>
    </main>
  )
}


function billingEvidence(scan: Scan, cell: Cell, check: string, review: Review): [string, Span][] {
  const links: [string, Span][] = []
  const row = cell.row == null ? undefined : scan.line_items[cell.row]
  const description = cell.row == null ? '' : review.line_items[cell.row]?.description?.toLowerCase()
  const rule = check.split('__')[1]
  const term = ({fx: 'exchange', discount: 'journal', reversal: 'journal', credit: 'journal',
    debit: 'journal', duplicate: 'filing', included: 'filing', deposit: 'deposit',
    bounds: 'screening', pieces: 'handling', zone: 'fuel'} as Record<string,string>)[rule]
    ?? (description || cell.key)
  const heading = ({tier: 'base_carriage', blocks: 'storage', hours: 'equipment',
    credit: 'adjustments', debit: 'adjustments', reversal: 'adjustments',
    deposit: 'advance', included: 'bundles'} as Record<string, string>)[rule] ?? term
  const clause = (rule.startsWith('condition_') ? scan.fields[rule] : null) ?? scan.fields['contract_' + heading] ?? scan.fields['terms_' + term]
  if (clause) {
    links.push(['Contract', clause])
    if (scan.fields.valid_from) links.push(['Effective from', scan.fields.valid_from])
    if (scan.fields.valid_through) links.push(['Effective through', scan.fields.valid_through])
  }
  if (row?.basis_as_posted) links.push(['Posting basis', row.basis_as_posted])
  if (rule === 'product' && row && !row.basis_as_posted && !row.quantity && !row.unit_price) {
    const basis = review.checks.find(c => c.id === check)?.calculation?.basis
    for (const [field, value] of Object.entries(row)) {
      if (value && basis === 'Printed calculation · ' + value.raw) links.push([label(field), value])
    }
  }
  if (rule === 'sum' && row) {
    for (const field of ['freight', 'base', 'fuel', 'handling', 'screen', 'screening']) {
      const amount = row[field]
      if (amount) links.push([label(field), amount])
    }
  }
  if ((rule === 'product' || rule.startsWith('condition_')) && row) {
    if (row.quantity) links.push(['Quantity', row.quantity])
    if (row.unit_price) links.push(['Rate', row.unit_price])
  }
  if (rule === 'rollup') {
    for (const [key, value] of Object.entries(scan.fields)) {
      if (key.endsWith('_carried') && value) links.push([label(key), value])
    }
  }
  if (row?.lot && !review.corrections.some(e => e.row === cell.row && ['lot','term'].includes(e.field))) {
    for (const {source, target} of scan.links) {
      const lot = scan.tables[source.table].rows[source.row][source.column]
      if (lot?.page !== row.lot.page || !lot.bbox.every((x,i) => x === row.lot!.bbox[i])) continue
      const register = scan.tables[target.table]
      register.rows[target.row].forEach((span, i) => {
        if (span) links.push([register.headers[i].raw, span])
      })
    }
  }
  if (row?.original) links.push(['Original basis', row.original])
  if (rule === 'balance') {
    if (scan.fields.total) links.push(['Invoice total', scan.fields.total])
    if (scan.fields.amount_paid) links.push(['Deposit', scan.fields.amount_paid])
  }
  if (rule === 'carry') {
    scan.line_items.forEach((item, i) => {
      const group = item.adjustment || item.posting ? 'adjustments' : item.freight || item.base ? 'freight' : 'services'
      if (cell.key === group + '_carried' && item.amount) links.push(['Item ' + (i + 1), item.amount])
    })
  }
  return links
}

function CheckCounts({review}: {review: Review}) {
  const counts = {Arithmetic: [0,0,0], Contract: [0,0,0], Reconciliation: [0,0,0]}
  for (const {id, outcome} of review.checks) {
    if (id === 'corrected_payable' || id === 'corrected_total') continue
    const group = /__(sum|product)$|^item_\d+_(amount|gross)$/.test(id) ? counts.Arithmetic
      : id.startsWith('item_') || id.startsWith('condition_') || id === 'amount_paid__deposit' ? counts.Contract : counts.Reconciliation
    group[0]++
    if (outcome === 'fail') group[1]++
    if (outcome === 'unknown') group[2]++
  }
  return <section aria-label="Check coverage">{Object.entries(counts).map(([name, [all, failed, unknown]]) =>
    <p key={name}>{name} · {all - unknown}/{all} tested · {failed} failed · {unknown} unresolved</p>
  )}</section>
}
