import { useEffect, useState, type ReactNode } from 'react'
import { LuInfo } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/responsive-dialog'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { GLOSSARY, type GlossaryTerm } from '../glossary'

/** ⓘ with an explanation: a tooltip on hover (desktop), a popup on tap (phones / tablets). Use term="key" from glossary.ts, or text="...". */
interface InfoProps { term?: GlossaryTerm | string; text?: ReactNode; title?: ReactNode }

const TOUCH = '(hover: none), (pointer: coarse)'

/** True on touch screens, where hover tooltips never show. */
export function useTouch() {
  const [touch, setTouch] = useState(() => typeof window !== 'undefined' && !!window.matchMedia?.(TOUCH).matches)
  useEffect(() => {
    const mql = window.matchMedia?.(TOUCH)
    if (!mql) return undefined
    const on = () => setTouch(mql.matches)
    mql.addEventListener('change', on)
    return () => mql.removeEventListener('change', on)
  }, [])
  return touch
}

const btn = 'inline-flex align-middle text-muted-foreground hover:text-foreground focus-visible:text-foreground ml-1'

export default function Info({ term, text, title }: InfoProps) {
  const touch = useTouch()
  const [open, setOpen] = useState(false)
  const [label, setLabel] = useState('')
  const body = text || (term ? GLOSSARY[term as GlossaryTerm] : null)
  if (!body) return null

  if (touch) {
    return (
      // React events bubble out of portals: keep taps in the popup from sorting a table, opening a row …
      <span className="contents" onClick={(e) => e.stopPropagation()}>
        <button type="button" aria-label="What does this mean?" className={`${btn} p-1 -m-1`}
          onClick={(e) => {
            e.stopPropagation(); e.preventDefault()
            // no title given: use the label the ⓘ sits next to ("Quantity sizing", "Initial SL 30%" …)
            setLabel((e.currentTarget.parentElement?.parentElement?.textContent || '').trim().slice(0, 60))   // button → wrapper → label
            setOpen(true)
          }}>
          <LuInfo className="size-4" />
        </button>
        <Dialog open={open} onOpenChange={setOpen}>
          <DialogContent className="max-w-sm">
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2 text-base"><LuInfo className="shrink-0" /> {title || label || 'What does this mean?'}</DialogTitle>
              <DialogDescription className="text-sm leading-relaxed text-foreground">{body}</DialogDescription>
            </DialogHeader>
            <DialogFooter><Button className="w-full sm:w-auto" onClick={() => setOpen(false)}>Got it</Button></DialogFooter>
          </DialogContent>
        </Dialog>
      </span>
    )
  }

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button type="button" aria-label="What does this mean?" onClick={(e) => e.stopPropagation()} className={`${btn} cursor-help`}>
          <LuInfo className="size-3.5" />
        </button>
      </TooltipTrigger>
      <TooltipContent className="max-w-72 text-xs leading-relaxed">{body}</TooltipContent>
    </Tooltip>
  )
}

/** Label followed by an ⓘ (the label is the popup's title on phones). */
export function Term({ children, term, text }: InfoProps & { children: ReactNode }) {
  return <span className="inline-flex items-center">{children}<Info term={term} text={text} title={children} /></span>
}
