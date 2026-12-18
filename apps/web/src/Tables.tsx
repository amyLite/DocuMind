import { label, type Scan, type Span } from './data'

export function Tables({ scan, highlight, selected }: {
  scan: Scan
  highlight: (span: Span) => void
  selected?: Span
}) {
  const links = new Map(scan.links.map(({ source, target }) => [
    [source.table, source.row, source.column].join('/'), target,
  ]))
  return (
    <>
      <p>Original readings · Select a cell to see its location. Linked IDs also show the matching reference.</p>
      {scan.tables.map((table, i) => (
        <section key={i}>
          <h3>Page {table.page} · {label(table.role)} · {table.rows.length} rows</h3>
          <div className="table-scroll" tabIndex={0}>
            <table aria-label={`Page ${table.page} ${table.role}`}>
              <thead>
                <tr>{table.headers.map((h, j) => (
                  <th key={j} scope="col"><button onClick={() => highlight(h)}>{h.raw}</button></th>
                ))}</tr>
              </thead>
              <tbody>
                {table.rows.map((row, n) => (
                  <tr key={n}>
                    {row.map((cell, j) => {
                      const link = links.get([i, n, j].join('/'))
                      const reference = link && scan.tables[link.table].rows[link.row][link.column]
                      return (
                        <td key={j}>
                          {cell ? (
                            <button aria-pressed={selected === cell} onClick={() => highlight(cell)}>
                              {cell.raw}
                            </button>
                          ) : '—'}
                          {reference && (
                            <button className="reference" onClick={() => highlight(reference)}>
                              See p. {reference.page}
                            </button>
                          )}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ))}
    </>
  )
}
