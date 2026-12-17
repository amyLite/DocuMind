import { useMemo, useState, useRef, useEffect } from 'react'
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  CircleHelp,
  Download,
  FileJson,
  FileSpreadsheet,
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
  calculated_balance: 'Calculated balance',
  net_sum: 'Net amount',
}
const cargoChecks: Record<string, string> = {
  amount: 'Line amount',
  chargeable_weight: 'Chargeable weight',
  po_rate: 'PO rate',
  duplicate_documentation: 'Duplicate documentation',
  service_credit: 'Service credit',
  quantity: 'Billed weight',
  unit_price: 'Billed rate',
}
function checkName(check: string, items: Scan['line_items']) {
  const match = /^item_(\d+)_(.+)$/.exec(check)
  if (match) {
    const row = items[Number(match[1]) - 1]
    if (row?.air_waybill && cargoChecks[match[2]]) {
      const line = row.line_number?.value ?? match[1]
      return `Page ${row.air_waybill.page} · Line ${line} · ${cargoChecks[match[2]]}`
    }
  }
  return names[check] ?? label(check)
}
const checkTarget = (check: string, items: Scan['line_items']) => {
  if (check === 'closing_balance' || check === 'transaction_count') return id(check)
  const transaction = /^transaction_(\d+)_balance$/.exec(check)
  if (transaction) return id('balance', Number(transaction[1]) - 1)
  if (/^page_\d+_subtotal$/.test(check)) return id(check)
  const item = /^item_(\d+)_/.exec(check)
  if (item) {
    const index = Number(item[1]) - 1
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

export function Workspace({ file, scan, clear }: { file: File; scan: Scan; clear: () => void }) {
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
    review_reasons: scan.review_reasons,
    corrections: [],
    status: 'review',
  })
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
  const failures = review.checks.filter((c) => c.outcome === 'fail')
  const cells: Cell[] = []
  const add = (source: Scan['fields'], normalized: Review['fields'], row?: number) => {
    for (const [key, original] of Object.entries(source)) {
      if (!statement && row == null && !original && !required.includes(key)) continue
      cells.push({ key, original, value: normalized[key], row })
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
  const problem = (c: Cell) => {
    if (noGross(c)) return ''
    if (balanceGap && c.key === 'balance_due') return 'Check'
    return failures.some((f) => target(f.id) === keyOf(c))
      ? 'Mismatch'
      : c.value != null
        ? ''
        : c.original?.candidates.length
          ? 'Conflict'
          : c.original
            ? 'Unclear'
            : 'Missing'
  }
  const flagged = cells.filter(problem)
  const fields = cells
    .filter((c) => c.row == null && !summary.includes(c))
    .sort((a, b) => Number(!!problem(b)) - Number(!!problem(a)))
  const active = cells.find((c) => keyOf(c) === selected)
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
    setSelected(keyOf(cell))
    setInput(cell.value ?? '')
    setCandidate(-1)
    setError('')
    requestAnimationFrame(() =>
      document.getElementById('cell-' + keyOf(cell))?.scrollIntoView({ block: 'nearest' }),
    )
  }
  async function change(cell: Cell, reset = false) {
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
    const calculation = open
      ? failures.find((failure) => failure.calculation && target(failure.id) === key)?.calculation
      : null
    const weight = c.key === 'quantity' && c.row != null && rows[c.row].air_waybill
    const metric =
      c.key === 'transaction_count'
        ? 'count'
        : weight
          ? 'weight'
          : c.key === 'unit_price'
            ? 'rate'
            : 'amount'
    const changed = edits.some((e) => id(e.field, e.row) === key)
    const source = c.original
    const current = open ? spans[0] : undefined
    const protectedField = ['tax_included', 'discount_included', 'account_reference'].includes(
      c.key,
    )
    const title =
      inSummary && c.row != null
        ? (review.line_items[c.row].description ?? 'Item ' + (c.row + 1))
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
          onClick={() => (open ? setSelected('') : select(c, inSummary))}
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
            {calculation && (
              <div className="calculation" role="group" aria-label="Mismatch calculation">
                <div>
                  <span>Calculated {metric}</span>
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
                <button
                  type="button"
                  disabled={saving || input === calculation.expected}
                  onClick={() => {
                    setInput(calculation.expected)
                    setError('')
                  }}
                >
                  Use calculated {metric}
                </button>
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
                  onChange={(e) => setInput(e.target.value)}
                  autoFocus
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
  const issue = failures[0]
  const first =
    (issue && cells.find((c) => keyOf(c) === target(issue.id))) ||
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
        <strong title={file.name}>{file.name}</strong>
        <div className="spacer" />
        <button onClick={clear} aria-label="Clear session">
          <X /> Clear
        </button>
        <div className="export" ref={exportBox}>
          <button
            className="primary"
            disabled={saving || (!!active && input !== (active.value ?? ''))}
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
        <Preview file={file} scan={scan} spans={spans} />
        <section className="inspector" aria-label={'Review ' + kind}>
          <h2>
            Review {kind} <small>{edits.length ? edits.length + ' edited' : 'Draft'}</small>
          </h2>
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
                {issue?.id === 'invoice_sum'
                  ? 'Check the gross total against the subtotal, adjustments and tax.'
                  : !issue && balanceGap
                    ? 'Check for a payment, credit or adjustment.'
                    : 'Select to inspect the source and correct the value.'}
              </span>
              <span className="count">{flagged.length}</span>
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
          <nav>
            {['Fields', rowTab, 'Checks'].map((name) => (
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
                    {cells.filter((c) => c.row === i).map((c) => renderCell(c))}
                  </section>
                ))
              ))}
            {tab === 'Checks' && (
              <>
                {[...review.checks]
                  .sort((a, b) => Number(b.outcome === 'fail') - Number(a.outcome === 'fail'))
                  .map((c) => {
                    const link = cells.find((cell) => keyOf(cell) === target(c.id))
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
