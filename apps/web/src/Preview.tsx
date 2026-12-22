import { useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, Minus, Plus, Scan as Fit, LoaderCircle } from 'lucide-react'
import type { PDFDocumentProxy, RenderTask } from 'pdfjs-dist'
import workerSrc from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import type { Scan, Span } from './data'

export function Preview({ file, scan, spans, selectedPage, onPageChange }: {
  file: File
  scan: Scan
  spans: Span[]
  selectedPage?: number
  onPageChange?: (page: number) => void
}) {
  const [localPage, setPage] = useState(1)
  const page = selectedPage ?? localPage
  const navigate = onPageChange ?? setPage
  const [zoom, setZoom] = useState(100)
  const [error, setError] = useState(false)
  const [pdf, setPdf] = useState<PDFDocumentProxy>()
  const [picture, setPicture] = useState('')
  const [rendered, setRendered] = useState(0)
  const canvas = useRef<HTMLCanvasElement>(null)
  const mark = useRef<HTMLDivElement>(null)
  useEffect(() => {
    let disposed = false
    let cleanup = () => {}
    async function load() {
      const buffer = await file.arrayBuffer()
      const bytes = new Uint8Array(buffer)
      if (bytes[0] !== 37) {
        if (disposed) return
        const url = URL.createObjectURL(
          new Blob([buffer], { type: bytes[0] === 137 ? 'image/png' : 'image/jpeg' }),
        )
        setPicture(url)
        cleanup = () => URL.revokeObjectURL(url)
        return
      }
      const lib = await import('pdfjs-dist')
      if (disposed) return
      lib.GlobalWorkerOptions.workerSrc = workerSrc
      const task = lib.getDocument({ data: buffer, useWasm: false, maxImageSize: 16000000 })
      cleanup = () => {
        void task.destroy()
      }
      const document = await task.promise
      if (!disposed) setPdf(document)
    }
    load().catch(() => {
      if (!disposed) setError(true)
    })
    return () => {
      disposed = true
      cleanup()
    }
  }, [file])

  useEffect(() => {
    if (!pdf) return
    let cancelled = false
    let task: RenderTask | undefined
    setRendered(0)
    pdf
      .getPage(page)
      .then(async (sheet) => {
        if (cancelled || !canvas.current) return
        const base = sheet.getViewport({ scale: 1 })
        const scale = Math.min(2200 / base.width, Math.sqrt(15500000 / (base.width * base.height)))
        const viewport = sheet.getViewport({ scale })
        const target = canvas.current
        target.width = Math.ceil(viewport.width)
        target.height = Math.ceil(viewport.height)
        task = sheet.render({ canvas: target, viewport })
        await task.promise
        if (!cancelled) setRendered(page)
      })
      .catch(() => {
        if (!cancelled) setError(true)
      })
    return () => {
      cancelled = true
      task?.cancel()
    }
  }, [page, pdf])

  useEffect(() => {
    if (spans[0]) setPage(spans[0].page)
  }, [spans])
  useEffect(() => {
    if (rendered === page) mark.current?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [spans, page, rendered, zoom])

  return (
    <section className="preview" aria-label="Document preview">
      <div className="tools">
        <button aria-label="Previous page" disabled={page === 1} onClick={() => navigate(page - 1)}>
          <ChevronLeft />
        </button>
        <span>
          Page {page} of {scan.pages.length}
        </span>
        <button
          aria-label="Next page"
          disabled={page === scan.pages.length}
          onClick={() => navigate(page + 1)}
        >
          <ChevronRight />
        </button>
        <b>{scan.pages[page - 1].method}</b>
        <div className="spacer" />
        <button aria-label="Zoom out" disabled={zoom === 50} onClick={() => setZoom(zoom - 25)}>
          <Minus />
        </button>
        <span>{zoom}%</span>
        <button aria-label="Zoom in" disabled={zoom === 250} onClick={() => setZoom(zoom + 25)}>
          <Plus />
        </button>
        <button aria-label="Fit to width" onClick={() => setZoom(100)}>
          <Fit />
        </button>
      </div>
      <div className="paper-area">
        {error ? (
          <p role="alert">Preview unavailable. Check the original file before exporting.</p>
        ) : (
          <div className="sheet" style={{ width: zoom + '%' }}>
            {picture ? (
              <img
                src={picture}
                alt={
                  scan.document_type === 'bank_statement'
                    ? 'Original statement'
                    : scan.document_type === 'passport'
                      ? 'Original passport'
                      : 'Original invoice'
                }
                onLoad={() => setRendered(1)}
                onError={() => setError(true)}
              />
            ) : (
              <canvas
                ref={canvas}
                aria-label={
                  scan.document_type === 'bank_statement'
                    ? 'Original statement'
                    : scan.document_type === 'passport'
                      ? 'Original passport'
                      : 'Original invoice'
                }
                style={{ visibility: rendered === page ? 'visible' : 'hidden' }}
              />
            )}
            {rendered !== page ? (
              <LoaderCircle className="spin" />
            ) : (
              spans
                .filter((s) => s.page === page)
                .map(({ bbox: [l, t, r, b] }, i) => (
                  <div
                    className="highlight"
                    key={i}
                    data-testid="highlight"
                    ref={i === 0 ? mark : null}
                    style={{
                      left: l * 100 + '%',
                      top: t * 100 + '%',
                      width: (r - l) * 100 + '%',
                      height: (b - t) * 100 + '%',
                    }}
                  />
                ))
            )}
          </div>
        )}
      </div>
    </section>
  )
}
