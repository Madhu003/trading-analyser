/** Segmented tabs: items = [{ id, label, count? }] */
export default function Tabs({ items, value, onChange }) {
  return (
    <div className="seg-tabs" role="tablist">
      {items.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} className={value === t.id ? 'active' : ''}
          onClick={() => onChange(t.id)}>
          {t.label}{t.count != null && <span className="count">{t.count}</span>}
        </button>
      ))}
    </div>
  )
}
