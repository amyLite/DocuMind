import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowUpRight,
  BookUser,
  CircleHelp,
  CodeXml,
  FileCheck2,
  Landmark,
  LoaderCircle,
  LockKeyhole,
  ReceiptText,
  ScanLine,
  SlidersHorizontal,
  Upload,
  X,
} from 'lucide-react'
import '@fontsource-variable/inter'
import './style.css'
import { request, scanEvents, type Scan } from './data'
import { DocumentArt, SampleArt } from './ScanArt'
import { Workspace } from './Review'
import { PassportReview } from './PassportReview'

const Developer = lazy(() => import('./Developer'))

const types = {
  auto: ['Auto-detect', ScanLine],
  invoice: ['Invoice', ReceiptText],
  bank_statement: ['Bank statement', Landmark],
  passport: ['Passport', BookUser],
} as const
type Kind = Exclude<keyof typeof types, 'auto'>

const samples = [
  ['conflict', 'Total mismatch', 'Correct a total', '#e88739'],
  ['binding', 'Line items', 'Inspect charges', '#16877d'],
  ['statement', 'Bank statement', 'Check balances', '#4282de'],
  ['paid', 'Multiple pages', 'Trace a payment', '#876aca'],
]

const INTERACTIVE_BUDGET_MS = 5000
type Phase = 'pending' | 'cancelled' | 'timeout' | 'unavailable' | 'done'

function App() {
  const [route, setRoute] = useState(window.location.hash)
  const docs = route === '#developer' || route.startsWith('#developer/')
  const [session, setSession] = useState<{ file: File; scan: Scan; ai: boolean; phase: Phase }>()
  const [scanning, setScanning] = useState(false)
  const [drag, setDrag] = useState(false)
  const [error, setError] = useState('')
  const [kind, setKind] = useState<keyof typeof types>('auto')
  const [enabled, setEnabled] = useState<Kind[]>([])
  const [legacyServer, setLegacyServer] = useState(false)
  const [retry, setRetry] = useState<File>()
  const [ai, setAi] = useState(false)
  const [locale, setLocale] = useState('')
  const [ocr, setOcr] = useState<boolean>()
  const abort = useRef<AbortController | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const help = useRef<HTMLDialogElement>(null)
  const settings = useRef<HTMLDialogElement>(null)
  const passportOnly = kind === 'passport' || (enabled.length === 1 && enabled[0] === 'passport')
  const invoiceAI = enabled.includes('invoice') && (kind === 'invoice' || kind === 'auto')
  const canConfigure = !session && !passportOnly && enabled.length > 0
  const useAI = ai && invoiceAI
  useEffect(() => {
    function navigate() {
      setRoute(window.location.hash)
    }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])
  useEffect(() => {
    if (docs) {
      help.current?.close()
      settings.current?.close()
    } else {
      document.title = 'DocuMind · Document review'
      window.scrollTo(0, 0)
    }
  }, [docs])
  useEffect(() => {
    fetch('/health/ready')
      .then((r) => {
        if (!r.ok) throw new Error('Scanner unavailable')
        return r.json()
      })
      .then((info) => {
        setOcr(info.rapidocr)
        setLegacyServer(!Array.isArray(info.document_types))
        const supported: Kind[] = info.document_types ?? ['invoice', 'bank_statement']
        setEnabled(supported.filter((key) => Object.hasOwn(types, key)))
      })
      .catch(() => setError('Local scanner unavailable. Check the server and reload.'))
    return () => abort.current?.abort()
  }, [])
  function clear() {
    abort.current?.abort()
    abort.current = null
    setSession(undefined)
    setKind('auto')
    setRetry(undefined)
    setScanning(false)
    setError('')
    setDrag(false)
  }
  async function scan(source: File | string) {
    if (scanning) return
    const controller = new AbortController()
    abort.current = controller
    setError('')
    setScanning(true)
    setRetry(undefined)
    try {
      let file: File
      if (typeof source === 'string') {
        const demo = await fetch('/demo/' + source, { signal: controller.signal })
        if (!demo.ok) throw new Error('Sample document unavailable.')
        file = new File([await demo.blob()], source + '.pdf', { type: 'application/pdf' })
      } else file = source
      if (file.size > 15000000) throw new Error('Choose a file up to 15 MB.')
      const data = new FormData()
      data.append('file', file, 'document')
      data.append('document_type', kind)
      function accept(scan: Scan) {
        if (scan.document_type !== 'unknown') return
        throw new Error(
          'Could not identify one document type. Choose a type or try a clearer file.',
        )
      }
      performance.mark('scan-start')
      if (locale && !passportOnly) data.append('locale', locale)
      if (!useAI) {
        const result = await request<Scan>('/v1/scan', data, controller.signal)
        if (controller.signal.aborted) return
        performance.mark('first-review-data')
        accept(result)
        setSession({ file, scan: result, ai: false, phase: 'done' })
        return
      }
      let preview: Scan | undefined
      let deadline: number | undefined
      const finish = (phase: Phase, scan = preview) => {
        if (!scan || abort.current !== controller) return
        setSession((current) =>
          current?.scan === preview && current?.phase === 'pending'
            ? { file, scan, ai, phase }
            : current,
        )
      }
      try {
        for await (const event of scanEvents(data, controller.signal)) {
          if (controller.signal.aborted || abort.current !== controller) return
          if (!('scan' in event)) {
            if (!preview) throw new Error(event.detail)
            finish(event.phase === 'timeout' ? 'timeout' : 'unavailable')
            return
          }
          accept(event.scan)
          if (preview) {
            finish('done', event.scan)
            return
          }
          performance.mark('first-review-data')
          setSession({ file, scan: event.scan, ai, phase: event.phase })
          if (event.phase === 'pending') {
            preview = event.scan
            deadline = window.setTimeout(() => {
              finish('timeout')
              controller.abort()
            }, INTERACTIVE_BUDGET_MS)
          }
        }
      } catch (error) {
        if (!preview) throw error
        if (!controller.signal.aborted) finish('unavailable')
      } finally {
        window.clearTimeout(deadline)
      }
    } catch (e) {
      if (!controller.signal.aborted) {
        setError((e as Error).message)
        if (typeof source !== 'string' && source.size <= 15000000) setRetry(source)
      }
    } finally {
      if (abort.current === controller) setScanning(false)
    }
  }
  return (
    <>
      <header className={docs ? 'developer-header' : session ? 'review-header' : undefined}>
        <div className="brand">
          <span>
            <ScanLine />
          </span>
          DocuMind
        </div>
        <div className="app-tabs" role="navigation" aria-label="Main">
          <a href="#scanner" aria-current={!docs ? 'page' : undefined}>
            <ScanLine /> Scanner
          </a>
          <a href="#developer" aria-current={docs ? 'page' : undefined}>
            <CodeXml /> Developer
          </a>
        </div>
        <div className="spacer" />
        <span className="local">
          <i /> Local mode
        </span>
        {!docs && canConfigure && (
          <button
            className="settings"
            aria-label="Scan settings"
            aria-haspopup="dialog"
            disabled={scanning}
            onClick={() => settings.current?.showModal()}
          >
            <SlidersHorizontal /> <span>Scan settings</span>
            {(locale || useAI) && <i aria-label="Custom settings active" />}
          </button>
        )}
        <button
          className="help"
          aria-label="Help"
          aria-haspopup="dialog"
          onClick={() => help.current?.showModal()}
        >
          <CircleHelp /> <span>Help</span>
        </button>
      </header>
      {docs && (
        <Suspense fallback={<p className="docs-loading" role="status">Loading documentation…</p>}>
          <Developer route={route} enabled={enabled} />
        </Suspense>
      )}
      {/* Keep the scanner mounted so switching tabs preserves draft edits and evidence. */}
      <div hidden={docs}>
        {session?.scan.document_type === 'passport' ? (
          <PassportReview file={session.file} scan={session.scan} clear={clear} />
        ) : session ? (
          <Workspace
            key={session.phase === 'done' ? 'final' : 'preliminary'}
            {...session}
            clear={clear}
            onEdit={() => {
              if (session.phase !== 'pending') return
              abort.current?.abort()
              setSession((current) => current && { ...current, phase: 'cancelled' })
            }}
          />
        ) : (
          <main className="start">
            <h1>Scan a document</h1>
            <p>Extract details and check them against the original document.</p>
            <fieldset className="kind-choice" disabled={scanning}>
              <legend className="sr-only">Document type</legend>
              {(['auto', ...enabled] as const).map((key) => {
                const [name, Icon] = types[key]
                return (
                  <label key={key}>
                    <input
                      type="radio"
                      name="kind"
                      value={key}
                      checked={kind === key}
                      onChange={() => setKind(key)}
                    />
                    <span><Icon />{name}</span>
                  </label>
                )
              })}
            </fieldset>
            {legacyServer && (
              <p className="offline" role="status">
                This server predates passport support. Run <code>python -m apps.api</code> in the
                updated DocuMind folder and open the address it prints. Look for Passport among the
                document types before uploading.
              </p>
            )}
            {error && <p role="alert">{error}</p>}
            {retry && (
              <div className="retry-actions">
                <button className="primary" onClick={() => scan(retry)}>
                  Retry this file
                </button>
                <button onClick={clear}>Clear file</button>
              </div>
            )}
            <section
              className={'drop' + (drag ? ' dragging' : '')}
              onDragOver={(e) => {
                e.preventDefault()
                setDrag(true)
              }}
              onDragLeave={(e) => {
                if (!(e.relatedTarget instanceof Node && e.currentTarget.contains(e.relatedTarget))) {
                  setDrag(false)
                }
              }}
              onDrop={(e) => {
                e.preventDefault()
                setDrag(false)
                const files = e.dataTransfer.files
                if (files.length === 1) void scan(files[0])
                else setError('Drop one document at a time.')
              }}
            >
              {scanning ? (
                <div role="status">
                  <LoaderCircle className="spin" />
                  <h2>Reading your document…</h2>
                  <button onClick={clear}>Cancel scan</button>
                </div>
              ) : (
                <>
                  <DocumentArt />
                  <h2>{drag ? 'Release to scan' : 'Drop your document here'}</h2>
                  <p>
                    PDF, PNG or JPEG <span>·</span> Up to 15&nbsp;MB <span>·</span>{' '}
                    {passportOnly ? '1 or 2 pages' : 'Up to 10 pages'}
                  </p>
                  <input
                    ref={input}
                    type="file"
                    hidden
                    accept=".pdf,.png,.jpg,.jpeg"
                    onChange={(e) => {
                      const file = e.target.files?.[0]
                      e.target.value = ''
                      if (file) void scan(file)
                    }}
                  />
                  <button className="primary" onClick={() => input.current?.click()}>
                    <Upload /> Choose file
                  </button>
                </>
              )}
            </section>
            <div className="privacy">
              <LockKeyhole /> Processed locally. Your files aren’t stored.
            </div>
            {ocr === false && (
              <p className="offline">OCR is unavailable. Use a PDF with selectable text.</p>
            )}
            {passportOnly ? (
              <p className="passport-tip">
                Keep both machine-readable lines visible on the identity page.
                To include the address page, put it second in the same PDF.
              </p>
            ) : (
              <>
                <div className="sample-title">
                  <h3>Try a sample</h3>
                  <span>Uses synthetic data</span>
                </div>
                <div className="samples">
                  {samples
                    .filter(([key]) => {
                      const type = key === 'statement' ? 'bank_statement' : 'invoice'
                      return enabled.includes(type) && (kind === 'auto' || kind === type)
                    })
                    .map(([key, title, subtitle, color]) => (
                      <button disabled={scanning} key={key} onClick={() => scan(key)}>
                        <span className="sample-icon" style={{ color }}>
                          <SampleArt sample={key} />
                        </span>
                        <span className="sample-copy">
                          <strong>{title}</strong>
                          {subtitle}
                        </span>
                        <ArrowUpRight />
                      </button>
                    ))}
                </div>
              </>
            )}
          </main>
        )}
      </div>
      <dialog ref={help} aria-label="Help">
        <button aria-label="Close help" className="close" onClick={() => help.current?.close()}>
          <X />
        </button>
        <FileCheck2 />
        <h2>Reviewing a document</h2>
        <p>
          Upload an invoice, a single-account bank statement or a passport with an optional matching back page. DocuMind
          reads selectable text first and uses local OCR for scans when installed. Images are
          limited to 16 megapixels.
        </p>
        <p>
          Select a field to highlight its source. Use the arrow keys to move between fields, Enter
          to edit and Escape to close. Apply a correction to run the checks again.
        </p>
        <p>
          Export a draft or confirm your review in the export menu. Clear removes the file and edits
          from this tab. Downloaded files remain on your device.
        </p>
        <button className="primary" onClick={() => help.current?.close()}>
          Got it
        </button>
      </dialog>
      {canConfigure && (
        <dialog className="options" ref={settings} aria-label="Scan settings">
          <button
            aria-label="Close settings"
            className="close"
            onClick={() => settings.current?.close()}
          >
            <X />
          </button>
          <SlidersHorizontal />
          <h2>Scan settings</h2>
          <p>These preferences apply to new scans in this tab.</p>
          <label>
            Date format
            <select value={locale} onChange={(e) => setLocale(e.target.value)}>
              <option value="">Keep ambiguous dates for review</option>
              <option value="en-GB">Day / month / year</option>
              <option value="en-US">Month / day / year</option>
            </select>
          </label>
          {invoiceAI && (
            <label className="ai-option">
              <input type="checkbox" checked={ai} onChange={(e) => setAi(e.target.checked)} />
              <span>
                Use local Qwen
                <small>
                  Help interpret unclear invoice columns and billing terms. Requires the local model.
                </small>
              </span>
            </label>
          )}
          <button className="primary" onClick={() => settings.current?.close()}>Done</button>
        </dialog>
      )}
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
