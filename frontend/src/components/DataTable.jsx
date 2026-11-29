import { useMemo, useState } from 'react'

/** columns: [{ key, label, render?(row), align?, sortValue?(row) }] */
export default function DataTable({ columns, rows, empty = 'No rows', initialSort, maxRows, onRowClick, isSelected }) {
  const [sort, setSort] = useState(initialSort || null)
  const [showAll, setShowAll] = useState(false)

  const sorted = useMemo(() => {
    if (!sort) return rows
    const col = columns.find((c) => c.key === sort.key)
    const val = col?.sortValue || ((r) => r[sort.key])
    return [...rows].sort((a, b) => {
      const x = val(a), y = val(b)
      if (x == null) return 1
      if (y == null) return -1
      return (x > y ? 1 : x < y ? -1 : 0) * (sort.dir === 'asc' ? 1 : -1)
    })
  }, [rows, sort, columns])

  if (!rows?.length) return <p className="muted empty">{empty}</p>
  const visible = maxRows && !showAll ? sorted.slice(0, maxRows) : sorted

  const toggle = (key) =>
    setSort((s) => (s?.key === key ? { key, dir: s.dir === 'asc' ? 'desc' : 'asc' } : { key, dir: 'desc' }))

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={c.align === 'left' ? 'left' : ''} onClick={() => toggle(c.key)}>
                {c.label}
                {sort?.key === c.key ? (sort.dir === 'asc' ? ' ▲' : ' ▼') : ''}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {visible.map((r, i) => (
            <tr
              key={i}
              onClick={onRowClick ? () => onRowClick(r) : undefined}
              className={`${onRowClick ? 'clickable' : ''} ${isSelected?.(r) ? 'selected' : ''}`}
            >
              {columns.map((c) => (
                <td key={c.key} className={c.align === 'left' ? 'left' : ''}>
                  {c.render ? c.render(r) : r[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {maxRows && rows.length > maxRows && (
        <button className="link" onClick={() => setShowAll((v) => !v)}>
          {showAll ? 'Show less' : `Show all ${rows.length}`}
        </button>
      )}
    </div>
  )
}
