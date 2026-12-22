import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowLeft, ArrowRight, ArrowUpRight, Check, ChevronDown, ChevronRight, CodeXml,
  Copy, Download, FileText, Info, Menu, Search, Terminal, X,
} from 'lucide-react'
import { guides, resources, type Guide, type Section, type Snippet } from './guides'
import './developer.css'
import { BenchmarkComparison } from './BenchmarkComparison'

function Inline({ text }: { text: string }) {
  return <>{text.split('`').map((part, i) => i % 2 ? <code key={i}>{part}</code> : part)}</>
}

function Example({ snippet }: { snippet: Snippet }) {
  const { language, code } = snippet
  const [state, setState] = useState('Copy')
  const pre = useRef<HTMLPreElement>(null)
  useEffect(() => {
    if (state === 'Copy') return
    const timer = window.setTimeout(() => setState('Copy'), 2400)
    return () => window.clearTimeout(timer)
  }, [state])

  async function copy() {
    try {
      await navigator.clipboard.writeText(code)
      setState('Copied')
    } catch {
      if (pre.current) window.getSelection()?.selectAllChildren(pre.current)
      setState('Select and copy')
    }
  }

  const Icon = language === 'Python' ? CodeXml : Terminal
  return (
    <div className={'snippet' + (language === 'Output' ? ' output' : '')}>
      <div className="snippet-bar">
        <Icon /> {language}
        <button onClick={copy} aria-live="polite">
          {state === 'Copied' ? <Check /> : <Copy />} {state}
        </button>
      </div>
      <pre ref={pre} tabIndex={0}><code>{language === 'Python'
        ? code.split(/("[^"\n]*"|\b(?:import|from|for|in|if|else|try|except|as|with|and|or|is|None|print)\b)/g)
          .map((word, i) => i % 2
            ? <span key={i} className={word.startsWith('"') ? 'literal' : 'keyword'}>{word}</span>
            : word)
        : code}</code></pre>
    </div>
  )
}

function Links({ items }: { items: string[][] }) {
  return items.map(([label, url]) => url.startsWith('#')
    ? <a key={url} href={url}>{label}<ArrowRight /></a>
    : <a key={url} href={url} target="_blank" rel="noopener noreferrer">{label}<ArrowUpRight /></a>)
}

function Topic({ section, enabled }: { section: Section; enabled: string[] }) {
  const { sample, snippets, rows, note, links } = section
  const type = sample === 'statement' ? 'bank_statement' : 'invoice'
  return (
    <>
      <p><Inline text={section.text} /></p>
      {section.comparison && <BenchmarkComparison />}
      {sample && (enabled.includes(type) ? (
        <a className="sample-download" href={'/demo/' + sample} download={sample + '.pdf'}>
          <FileText /> {sample}.pdf <Download />
        </a>
      ) : (
        <p className="sample-unavailable">Use <code>tests/fixtures/synthetic/{sample}.pdf</code> from the checkout.</p>
      ))}
      {snippets?.map((snippet) => <Example key={snippet.code} snippet={snippet} />)}
      {rows && (
        <table>
          <tbody>
            {rows.map(([name, value]) => (
              <tr key={name}><th scope="row">{name}</th><td>{value}</td></tr>
            ))}
          </tbody>
        </table>
      )}
      {note && <div className="dev-note"><Info /><p><Inline text={note} /></p></div>}
      {links && <div className="dev-links"><Links items={links} /></div>}
    </>
  )
}

function searchGuides(pages: Guide[], query: string) {
  const words = query.toLowerCase().trim().split(/\s+/)
  const matches = (text: string) => words.every((word) => text.toLowerCase().includes(word))
  return pages.flatMap((page) => {
    const href = '#developer/' + page.id
    if (matches(page.title + ' ' + page.id)) return [{ ...page, href, score: 0 }]
    const heading = page.sections.find((s) => matches(s.title))
    const section = heading ?? page.sections.find((s) =>
      matches([page.title, s.title, s.text, s.note, s.rows?.flat().join(' '),
        s.snippets?.map((snippet) => snippet.code).join(' ')].join(' ')))
    if (section) return [{ ...page, href: href + '/' + section.id, score: heading ? 1 : 2 }]
    return matches(page.summary) ? [{ ...page, href, score: 3 }] : []
  }).sort((a, b) => a.score - b.score)
}

function showTopic(section?: string) {
  const target = document.getElementById('topic-' + section)
  if (target) target.scrollIntoView()
  else window.scrollTo(0, 0)
  const focus = target ?? document.getElementById('developer-guide')
  focus?.focus({ preventScroll: true })
}

export default function Developer({ route, enabled }: { route: string; enabled: string[] }) {
  const [windows, setWindows] = useState(() => /Windows/.test(navigator.userAgent))
  const pages = useMemo(() => guides(windows), [windows])
  const [, requested, section] = route.split('/')
  const page = pages.find((p) => p.id === requested) ?? pages[0]
  const base = '#developer/' + page.id
  const index = pages.indexOf(page)
  const [query, setQuery] = useState('')
  const [menu, setMenu] = useState(false)
  const search = useRef<HTMLInputElement>(null)
  const sidebar = useRef<HTMLElement>(null)
  const results = searchGuides(pages, query)
  function dismiss() {
    setQuery('')
    setMenu(false)
  }
  useEffect(() => {
    document.title = page.title + ' · DocuMind Developer'
    dismiss()
    showTopic(section)
  }, [route, page.title, section])
  useEffect(() => {
    if (query) return
    const selected = sidebar.current?.querySelector<HTMLElement>('[aria-current="page"]')
    if (selected && sidebar.current) {
      const panel = sidebar.current
      if (selected.offsetTop < panel.scrollTop + 70 ||
          selected.offsetTop + selected.offsetHeight > panel.scrollTop + panel.clientHeight) {
        panel.scrollTop = selected.offsetTop - 90
      }
    }
  }, [route, query, menu])
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (document.querySelector('dialog[open]')) return
      if (e.key === 'Escape') {
        dismiss()
        search.current?.blur()
      }
      if (e.key === '/' && document.activeElement !== search.current &&
          !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault()
        setMenu(true)
        requestAnimationFrame(() => search.current?.focus())
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [])

  return (
    <main className="developer">
      <button className="docs-toggle" aria-expanded={menu} aria-controls="docs-topics"
        onClick={() => setMenu(!menu)}>
        <Menu /> {page.title} <ChevronDown />
      </button>
      <aside className={'docs-sidebar' + (menu ? ' expanded' : '')} id="docs-topics"
        aria-label="Documentation" ref={sidebar}>
        <div className="docs-search">
          <Search />
          <input type="search" placeholder="Search docs" aria-label="Search docs" ref={search}
            value={query} onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') sidebar.current?.querySelector('a')?.click()
            }} />
          {query ? <button aria-label="Clear search" onClick={() => {
            setQuery('')
            search.current?.focus()
          }}><X /></button> : <kbd>/</kbd>}
        </div>
        <div role="navigation" aria-label="Developer topics">
          {query.trim() && results.length > 0 && <h2>Matching topics</h2>}
          {results.length === 0 && <p role="status">No topics found. Try “OCR” or “API”.</p>}
          {results.map(({ id, group, title, icon: Icon, href, sections }, i) => (
            <div key={id}>
              {!query.trim() && group !== results[i - 1]?.group && <h2>{group}</h2>}
              <a href={href} aria-current={page.id === id ? 'page' : undefined}
                onClick={(event) => {
                  // Keep the filtered link intact until the browser has followed its hash.
                  if (route !== href) return
                  event.preventDefault()
                  dismiss()
                  showTopic(section)
                }}>
                <Icon />
                <span>
                  {title}
                  {query.trim() && href.split('/')[2] && (
                    <small>{sections.find((s) => s.id === href.split('/')[2])?.title}</small>
                  )}
                </span>
              </a>
            </div>
          ))}
        </div>
      </aside>
      <article id="developer-guide" tabIndex={-1} key={page.id}>
        <div className="dev-crumb"><CodeXml /> Developer <ChevronRight /> {page.group}</div>
        <h1>{page.title}</h1>
        <p className="docs-lead">{page.summary}</p>
        {page.platform && (
          <div role="group" aria-label="Terminal platform" className="platform">
            <button aria-pressed={!windows} onClick={() => setWindows(false)}>macOS / Linux</button>
            <button aria-pressed={windows} onClick={() => setWindows(true)}>Windows</button>
          </div>
        )}
        {page.sections.map((s, i) => (
          <section key={s.id} id={'topic-' + s.id} tabIndex={-1}>
            <h2>
              {page.id === 'quickstart' && <span>{i + 1}</span>}
              <a href={base + '/' + s.id}>{s.title}</a>
            </h2>
            <Topic section={s} enabled={enabled} />
          </section>
        ))}
        <div className="dev-pager">
          {index > 0 && <a href={'#developer/' + pages[index - 1].id}>
            <ArrowLeft /> {pages[index - 1].title}
          </a>}
          {index < pages.length - 1 && <a className="next" href={'#developer/' + pages[index + 1].id}>
            {pages[index + 1].title} <ArrowRight />
          </a>}
        </div>
      </article>
      <aside className="docs-outline">
        <div className="docs-anchors">
          <h2>On this page</h2>
          {page.sections.map((s) => <a key={s.id} href={base + '/' + s.id}
            aria-current={section === s.id ? 'location' : undefined}>{s.title}</a>)}
        </div>
        <h2>Resources</h2>
        <Links items={resources} />
      </aside>
    </main>
  )
}
