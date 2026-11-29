import { useId, useState } from 'react'
import { LuInfo } from 'react-icons/lu'
import { GLOSSARY } from '../glossary'

/** ⓘ button with an accessible tooltip. Use term="key" from glossary.js, or text="...". */
export default function Info({ term, text }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const body = text || GLOSSARY[term]
  if (!body) return null
  return (
    <span className="info" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button
        type="button"
        className="info-btn"
        aria-label="What does this mean?"
        aria-describedby={open ? id : undefined}
        onClick={(e) => { e.stopPropagation(); setOpen((v) => !v) }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
      >
        <LuInfo aria-hidden />
      </button>
      {open && <span role="tooltip" id={id} className="info-tip">{body}</span>}
    </span>
  )
}

/** Label followed by an ⓘ. */
export function Term({ children, term, text }) {
  return <span className="term">{children}<Info term={term} text={text} /></span>
}
