import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowUpRight,
  CircleHelp,
  CloudUpload,
  FileCheck2,
  LoaderCircle,
  LockKeyhole,
  ScanLine,
  X,
} from 'lucide-react'
import '@fontsource-variable/inter'
import './style.css'
import { request, scanEvents, type Scan } from './data'
import { Workspace } from './Review'

const samples = [
  ['conflict', 'Total mismatch', 'Correct a total', '#c98537'],
  ['binding', 'Line items', 'Inspect charges', '#16877d'],
  ['statement', 'Bank statement', 'Check balances', '#3c78ac'],
  ['paid', 'Multiple pages', 'Trace a payment', '#6569bf'],
]

function DocumentArt() {
  return (
    <svg className="art" viewBox="0 0 190 124" aria-hidden="true">
      <ellipse cx="95" cy="109" rx="66" ry="6" fill="#e1f0ee" />
      <g stroke="#9ecccb" fill="#e1f1ef" strokeWidth="1.4">
        <rect x="55" y="21" width="67" height="84" rx="6" transform="rotate(-15 88 63)" />
        <rect x="72" y="21" width="67" height="84" rx="6" transform="rotate(13 105 63)" />
      </g>
      <path
        d="M68 11h44l19 19v72q0 6-6 6H68q-6 0-6-6V17q0-6 6-6Z"
        fill="white"
        stroke="#19877f"
        strokeWidth="1.8"
      />
      <path d="M112 11v14q0 5 5 5h14" fill="#c4ebe5" stroke="#19877f" strokeWidth="1.7" />
      <path d="M75 30h23M75 38h15" stroke="#19877f" strokeWidth="4" strokeLinecap="round" />
      <path
        d="M75 53h27m9 0h8M75 62h27m9 0h8M75 71h18m18 0h8M75 82h44"
        stroke="#c2d6d8"
        strokeWidth="3"
        strokeLinecap="round"
      />
      <path d="M104 93h15" stroke="#19877f" strokeWidth="4" strokeLinecap="round" />
      <path d="M42 65h109" stroke="#12baa1" strokeWidth="9" opacity=".18" />
      <path d="M42 65h109" stroke="#07aa95" strokeWidth="2.3" strokeLinecap="round" />
      <path
        d="M36 26v10m-5-5h10m114 49v10m-5-5h10"
        stroke="#6ab9af"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <circle cx="155" cy="31" r="3" fill="#8bd5ca" />
      <circle cx="26" cy="77" r="2.5" fill="#8bd5ca" />
    </svg>
  )
}

function SampleArt({ color }: { color: string }) {
  return (
    <svg width="44" height="52" viewBox="0 0 44 52" aria-hidden="true">
      <rect x="5" y="2" width="34" height="46" rx="3" fill="white" stroke="#d2dbdf" />
      <path d="M8 3h28q2 0 2 2v8H6V5q0-2 2-2" fill={color} />
      <path d="M10 8h11" stroke="white" strokeWidth="2" />
      <path
        d="M10 19h12m6 0h6M10 24h8m10 0h6M10 31h24M10 35h24"
        stroke="#c5d2d7"
        strokeWidth="1.6"
      />
      <path d="M24 41h10" stroke={color} strokeWidth="2.6" />
    </svg>
  )
}

const INTERACTIVE_BUDGET_MS = 5000
type Phase = 'pending' | 'cancelled' | 'timeout' | 'unavailable' | 'done'

function App() {
  const [session, setSession] = useState<{ file: File; scan: Scan; ai: boolean; phase: Phase }>()
  const [scanning, setScanning] = useState(false)
  const [drag, setDrag] = useState(false)
  const [error, setError] = useState('')
  const [ai, setAi] = useState(false)
  const [locale, setLocale] = useState('')
  const [ocr, setOcr] = useState<boolean>()
  const abort = useRef<AbortController | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const help = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    fetch('/health/ready')
      .then((r) => r.json())
      .then((info) => setOcr(info.rapidocr))
      .catch(() => setError('Local scanner unavailable. Check the server and reload.'))
    return () => abort.current?.abort()
  }, [])
  function clear() {
    abort.current?.abort()
    abort.current = null
    setSession(undefined)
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
      data.append('document_type', 'auto')
      performance.mark('scan-start')
      if (locale) data.append('locale', locale)
      if (!ai) {
        const result = await request<Scan>('/v1/scan', data, controller.signal)
        if (controller.signal.aborted) return
        performance.mark('first-review-data')
        setSession({file, scan: result, ai, phase: 'done'})
        return
      }
      let preview: Scan | undefined
      let deadline: number | undefined
      const finish = (phase: Phase, scan = preview) => {
        if (!scan || abort.current !== controller) return
        setSession(current => current?.scan === preview && current?.phase === 'pending'
          ? {file, scan, ai, phase} : current)
      }
      try {
        for await (const event of scanEvents(data, controller.signal)) {
          if (controller.signal.aborted || abort.current !== controller) return
          if (!('scan' in event)) {
            if (!preview) throw new Error(event.detail)
            finish(event.phase === 'timeout' ? 'timeout' : 'unavailable')
            return
          }
          if (preview) {
            finish('done', event.scan)
            return
          }
          performance.mark('first-review-data')
          setSession({file, scan: event.scan, ai, phase: event.phase})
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
      if (!controller.signal.aborted) setError((e as Error).message)
    } finally {
      if (abort.current === controller) setScanning(false)
    }
  }
  return (
    <>
      <header>
        <div className="brand">
          <span>
            <ScanLine />
          </span>
          DocuMind
        </div>
        <div className="spacer" />
        <span className="local">
          <i /> Local mode
        </span>
        <button className="help" onClick={() => help.current?.showModal()}>
          <CircleHelp /> Help
        </button>
      </header>
      {session ? (
        <Workspace key={session.phase === 'done' ? 'final' : 'preliminary'}
          {...session} clear={clear} onEdit={() => {
            if (session.phase !== 'pending') return
            abort.current?.abort()
            setSession(current => current && {...current, phase: 'cancelled'})
          }} />
      ) : (
        <main className="start">
          <h1>Scan an invoice or bank statement</h1>
          <p>Review charges, transactions and balances against the original.</p>
          <section
            className={'drop' + (drag ? ' dragging' : '')}
            onDragOver={(e) => {
              e.preventDefault()
              setDrag(true)
            }}
            onDragLeave={() => setDrag(false)}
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
                  PDF, PNG or JPEG <span>·</span> Up to 15 MB <span>·</span> 10 pages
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
                  <CloudUpload /> Choose file
                </button>
              </>
            )}
          </section>
          {error && <p role="alert">{error}</p>}
          <div className="privacy">
            <LockKeyhole /> Processed on this device. No stored uploads.
          </div>
          {ocr === false && (
            <p className="offline">OCR is unavailable. Use a PDF with selectable text.</p>
          )}
          <div className="sample-title">
            <h3>Try a sample</h3>
            <span>Synthetic data</span>
          </div>
          <div className="samples">
            {samples.map(([key, title, subtitle, color]) => (
              <button disabled={scanning} key={key} onClick={() => scan(key)}>
                <SampleArt color={color} />
                <span>
                  <strong>{title}</strong>
                  {subtitle}
                </span>
                <ArrowUpRight />
              </button>
            ))}
          </div>
        </main>
      )}
      <dialog ref={help} aria-label="Help">
        <button aria-label="Close help" className="close" onClick={() => help.current?.close()}>
          <X />
        </button>
        <FileCheck2 />
        <h2>Reviewing a document</h2>
        <p>
          Choose one English invoice or a single-account bank statement. DocuMind reads selectable
          text first and uses local OCR for scans when installed. Images are limited to 16
          megapixels.
        </p>
        <p>
          Select a field to highlight its source. Use the arrow keys to move between fields, Enter
          to edit and Escape to close. Apply a correction to run the checks again.
        </p>
        <p>
          Export a draft or confirm your review in the export menu. Clear removes the file and edits
          from this tab. Downloaded files remain on your device.
        </p>
        {!session && (
          <label>
            Date format for the next scan
            <select value={locale} onChange={(e) => setLocale(e.target.value)}>
              <option value="">Keep ambiguous dates for review</option>
              <option value="en-GB">Day / month / year</option>
              <option value="en-US">Month / day / year</option>
            </select>
          </label>
        )}
        {!session && (
          <label>
            <input type="checkbox" checked={ai} onChange={(e) => setAi(e.target.checked)} />
            Use local Qwen for unclear table columns and billing terms
          </label>
        )}
        <button className="primary" onClick={() => help.current?.close()}>
          Got it
        </button>
      </dialog>
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
