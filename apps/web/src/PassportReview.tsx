import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, BookUser, CheckCircle2, Download, FileJson, RotateCcw, X } from 'lucide-react'
import { label, request, type Edit, type Field, type Review, type Scan, type Span } from './data'
import { Preview } from './Preview'

const extraNames = ['full_name', 'middle_name', 'father_name', 'parent_or_spouse_name']
const personal = ['surname', 'given_names', ...extraNames, 'date_of_birth', 'place_of_birth', 'sex', 'nationality']
const documentFields = [
  'passport_number',
  'issuing_country',
  'place_of_issue',
  'issue_date',
  'expiry_date',
  'issuing_authority',
]
const family = ['father_or_guardian_name', 'mother_name', 'spouse_name']
const backFields = ['back_passport_number', 'address', 'postal_code', 'file_number']
const previous = ['previous_passport_number', 'previous_issue_date', 'previous_place_of_issue']
const back = [...family, ...backFields, ...previous]
const notices: Record<string, string> = {
  passport_date_linked_by_mrz:
    'A printed date was linked using the machine-readable line. Verify the date and its label on the page.',
  mrz_nationality_recovered:
    'A second OCR reading of the nationality matches the printed code. The original line is shown under Checks.',
  mrz_nationality_uncertain: 'The MRZ nationality is unclear. Verify the printed code.',
  mrz_nationality_retry_unconfirmed: 'The second reading could not confirm the nationality.',
  mrz_recovered_on_retry: 'A second OCR reading recovered a machine-readable line.',
  mrz_name_may_be_truncated: 'The name may be shortened in the MRZ. Check the printed name.',
  passport_missing_core_fields:
    'Some identity details are missing or ambiguous. Check the original page.',
}
const titles: Record<string, string> = {
  passport_number_both_pages: 'Passport number matches on both pages',
  previous_issue_before_current: 'Previous issue date is no later than current issue date',
  mrz_format: 'MRZ line format',
  mrz_optional: 'Optional data check digit',
  mrz_composite: 'Combined check digit',
  passport_not_expired: 'Passport has not expired',
  calendar_date_of_birth: 'Birth date on calendar',
  calendar_expiry_date: 'Expiry date on calendar',
  birth_not_future: 'Birth date is not in the future',
  birth_before_issue: 'Birth before issue',
  issue_before_expiry: 'Issue before expiry',
  birth_before_expiry: 'Birth before expiry',
}
function checkTitle(id: string) {
  if (titles[id]) return titles[id]
  if (id.startsWith('compare_')) return label(id.slice(8)) + ' matches MRZ'
  return label(id.replace(/^mrz_/, '')) + ' check digit'
}

function exportPassport(scan: Scan, review: Review, full: boolean) {
  const payload = full
    ? { original: scan, ...review }
    : {
        document_type: 'passport',
        redacted: true,
        status: 'review',
        checks: review.checks.map(({ id, outcome }) => ({ id, outcome })),
        fields_present: Object.keys(review.fields).filter((k) => review.fields[k] != null),
      }
  const link = document.createElement('a')
  link.href = URL.createObjectURL(
    new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }),
  )
  link.download = full ? 'document-review.json' : 'document-redacted.json'
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 0)
}

export function PassportReview({
  file,
  scan,
  clear,
}: {
  file: File
  scan: Scan
  clear: () => void
}) {
  const twoPages = scan.pages.length === 2
  const [page, setPage] = useState(1)
  const [review, setReview] = useState<Review>(() => ({
    status: 'review',
    corrections: [],
    review_reasons: scan.review_reasons,
    fields: Object.fromEntries(
      [...personal, ...documentFields, ...(twoPages ? back : [])].map((key) => [key, scan.fields[key]?.value ?? null]),
    ),
    checks: scan.checks,
    line_items: [],
    transactions: [],
  }))
  const [checks, setChecks] = useState(false)
  const [active, setActive] = useState('')
  const [span, setSpan] = useState<Field | Span>()
  const [input, setInput] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [full, setFull] = useState(false)
  const exportDialog = useRef<HTMLDialogElement>(null)
  const controller = useRef(new AbortController())
  useEffect(() => {
    const abort = controller.current
    return () => abort.abort()
  }, [])
  const failures = review.checks.filter((c) => c.outcome === 'fail')
  const unknown = review.checks.filter((c) => c.outcome === 'unknown')
  const highlights = span
    ? [span, ...('additional_spans' in span ? span.additional_spans : [])]
    : []
  const dirty = !!active && input !== (review.fields[active] ?? '')
  const edits: Edit[] = review.corrections.map(({ field, value }) => ({ field, value }))

  function select(key = '') {
    if (key) setPage(back.includes(key) ? 2 : 1)
    setActive(key)
    setError('')
    setInput(review.fields[key] ?? '')
    setSpan(scan.fields[key] ?? undefined)
  }
  function showPage(number: number) {
    if (busy) return
    select()
    setChecks(false)
    setPage(number)
  }
  async function change(reset = false) {
    const next = edits.filter((e) => e.field !== active)
    if (!reset) next.push({ field: active, value: input.trim() })
    setBusy(true)
    setError('')
    try {
      const updated = await request<Review>(
        '/v1/validate',
        { result: scan, edits: next },
        controller.current.signal,
      )
      setReview(updated)
      setInput(updated.fields[active] ?? '')
    } catch (e) {
      if (!controller.current.signal.aborted) setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  function field(key: string) {
    const original = scan.fields[key]
    const machine = scan.fields['mrz_' + key]
    const changed = edits.some((e) => e.field === key)
    const open = active === key
    const compare = review.checks.find((c) => c.id === 'compare_' + key)
    const backMismatch = ['passport_number', 'back_passport_number'].includes(key) &&
      failures.some((c) => c.id === 'passport_number_both_pages')
    const mismatch = compare?.outcome === 'fail' || backMismatch
    const date = ['date_of_birth', 'issue_date', 'expiry_date', 'previous_issue_date'].includes(key)
    const Editor = key === 'address' ? 'textarea' : 'input'
    return (
      <div key={key} className={'cell' + (open ? ' open' : '')}>
        <button
          className="cellbutton"
          disabled={busy}
          aria-expanded={open}
          onClick={() => select(open ? '' : key)}
        >
          <span>
            {label(key)}
            {changed && <small className="edited">Edited</small>}
            {mismatch && <small className="issue">Mismatch</small>}
          </span>
          <strong>{review.fields[key] ?? 'Needs review'}</strong>
        </button>
        {open && (
          <form
            autoComplete="off"
            onSubmit={(e) => {
              e.preventDefault()
              void change()
            }}
          >
            <div className="source">
              {original && (
                <button type="button" onClick={() => setSpan(original)}>
                  Original · {[original.raw, ...original.additional_spans.map((s) => s.raw)].join(' · ')}
                </button>
              )}
              {machine && (
                <button type="button" onClick={() => setSpan(machine)}>
                  MRZ · {machine.raw}
                </button>
              )}
              {backMismatch && <div role="alert">The passport numbers on the front and back differ.</div>}
              {compare?.outcome === 'fail' && (
                <div role="alert">The reviewed value differs from the machine-readable line.</div>
              )}
              {!original && 'No source was found. Check the original page.'}
            </div>
            <Editor
              autoFocus
              aria-label={'Edit ' + label(key)}
              placeholder={date ? 'YYYY-MM-DD' : 'Enter a value'}
              autoComplete="off"
              spellCheck={false}
              disabled={busy}
              value={input}
              required
              maxLength={key === 'address' ? 512 : 160}
              onChange={(e) => setInput(e.target.value)}
            />
            {error && <p role="alert">{error}</p>}
            <div className="actions">
              {changed && (
                <button type="button" disabled={busy} onClick={() => change(true)}>
                  <RotateCcw />
                  Reset
                </button>
              )}
              <div className="spacer" />
              <button type="button" disabled={busy} onClick={() => select()}>
                Cancel
              </button>
              <button className="primary" disabled={busy || !dirty || !input.trim()}>
                Apply
              </button>
            </div>
          </form>
        )}
      </div>
    )
  }

  return (
    <main
      className="workspace passport"
      onKeyDown={(e) => {
        if (e.key === 'Escape' && !busy && !exportDialog.current?.open) select()
      }}
    >
      <div className="filebar">
        <BookUser />
        <strong>Passport</strong>
        <div className="spacer" />
        <button onClick={clear} aria-label="Clear session">
          <X /> Clear
        </button>
        <button
          className="primary"
          disabled={busy || dirty}
          onClick={() => {
            setFull(false)
            exportDialog.current?.showModal()
          }}
        >
          <Download /> Export
        </button>
      </div>
      <div className="split">
        <Preview file={file} scan={scan} spans={highlights} selectedPage={span?.page ?? page} onPageChange={showPage} />
        <section className="inspector" aria-label="Review passport">
          <h2>
            Review passport <small>{edits.length ? edits.length + ' edited' : 'Draft'}</small>
          </h2>
          <div className="identity-warning">
            The preview contains personal data. Checks cover consistency only.
          </div>
          <nav aria-label="Passport review">
            <button
              disabled={busy}
              aria-pressed={!checks && page === 1}
              onClick={() => showPage(1)}
            >
              {twoPages ? 'Front' : 'Details'}
            </button>
            {twoPages && (
              <button disabled={busy} aria-pressed={!checks && page === 2} onClick={() => showPage(2)}>
                Back
              </button>
            )}
            <button
              disabled={busy}
              aria-pressed={checks}
              onClick={() => {
                setChecks(true)
                setPage(1)
                select()
              }}
            >
              Checks{' '}
              {failures.length > 0 && <span className="issue">{failures.length} failed</span>}
              {unknown.length > 0 && <small>{unknown.length} unresolved</small>}
            </button>
          </nav>
          <div className="listing" key={checks ? 'checks' : page}>
            {scan.warnings.includes('mrz_incomplete_or_damaged') && (
              <p className="notice issue">
                Check the two machine-readable lines. Try a clearer image with the full page in
                view.
              </p>
            )}
            {scan.warnings
              .filter((w) => w !== 'mrz_incomplete_or_damaged')
              .map((w) => (
                <p key={w}>{notices[w] ?? label(w).replace('Mrz', 'MRZ')}</p>
              ))}
            {checks ? (
              <>
                <h3>Machine-readable zone (MRZ)</h3>
                {['mrz_line_1', 'mrz_line_2'].map((k, i) => {
                  const source = scan.fields[k]
                  return (
                    <div key={k}>
                      <button
                        className="mrz-line"
                        disabled={!source}
                        onClick={() => setSpan(source ?? undefined)}
                      >
                        Line {i + 1}
                        <code>{source?.raw ?? 'Unreadable'}</code>
                      </button>
                      {source?.candidates.map((alt, j) => (
                        <button className="mrz-line" key={j} onClick={() => setSpan(alt)}>
                          Other reading<code>{alt.raw}</code>
                        </button>
                      ))}
                    </div>
                  )
                })}
                {scan.fields.mrz_nationality_retry && (
                  <button
                    className="mrz-line"
                    onClick={() => setSpan(scan.fields.mrz_nationality_retry ?? undefined)}
                  >
                    Nationality reread<code>{scan.fields.mrz_nationality_retry.raw}</code>
                  </button>
                )}
                <h3>Source and date checks</h3>
                {[
                  ...failures,
                  ...unknown,
                  ...review.checks.filter((c) => c.outcome === 'pass'),
                ].map((c) => {
                  const fieldKey = c.id.replace(/^(compare_|calendar_|mrz_)/, '')
                  const target = c.id === 'passport_number_both_pages'
                    ? 'back_passport_number'
                    : c.id === 'previous_issue_before_current'
                    ? 'previous_issue_date'
                    : c.id.startsWith('compare_')
                    ? fieldKey
                    : c.id.startsWith('birth_')
                      ? 'date_of_birth'
                      : c.id === 'issue_before_expiry'
                        ? 'issue_date'
                        : c.id === 'passport_not_expired'
                          ? 'expiry_date'
                          : ''
                  const evidence =
                    scan.fields['mrz_' + fieldKey] ??
                    scan.fields.mrz_line_2 ??
                    scan.fields.mrz_line_1
                  return (
                    <button
                      className={'check ' + c.outcome}
                      key={c.id}
                      onClick={() => {
                        if (target) {
                          setChecks(false)
                          select(target)
                        } else setSpan(evidence ?? undefined)
                      }}
                    >
                      {c.outcome === 'pass' ? <CheckCircle2 /> : <AlertTriangle />}
                      {checkTitle(c.id)}
                      <strong>{c.outcome === 'unknown' ? 'Unresolved' : label(c.outcome)}</strong>
                    </button>
                  )
                })}
              </>
            ) : page === 2 ? (
              <>
                <h3>Back page details</h3>
                {backFields.map(field)}
                <h3>Family details</h3>
                {family.map(field)}
                <h3>Previous passport</h3>
                {previous.map(field)}
              </>
            ) : (
              <>
                <h3>Personal details</h3>
                {personal.filter((key) =>
                  !extraNames.includes(key) || scan.fields[key],
                ).map(field)}
                <h3>Document details</h3>
                {documentFields.map(field)}
              </>
            )}
          </div>
        </section>
      </div>
      <dialog ref={exportDialog} aria-label="Passport export">
        <button
          className="close"
          aria-label="Close export"
          onClick={() => exportDialog.current?.close()}
        >
          <X />
        </button>
        <FileJson />
        <h2>Export review</h2>
        <p>
          Redacted JSON includes check outcomes and field names. It excludes identity values, edits
          and original text.
        </p>
        <label>
          <input type="checkbox" checked={full} onChange={(e) => setFull(e.target.checked)} />
          Include personal data, original MRZ text and edits in this download
        </label>
        <button
          className="primary"
          onClick={() => {
            exportPassport(scan, review, full)
            exportDialog.current?.close()
          }}
        >
          Download {full ? 'full' : 'redacted'} JSON
        </button>
      </dialog>
    </main>
  )
}
