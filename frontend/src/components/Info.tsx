import { LuInfo } from 'react-icons/lu'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import type { ReactNode } from 'react'
import { GLOSSARY, type GlossaryTerm } from '../glossary'

/** ⓘ with an explanation tooltip. Use term="key" from glossary.js, or text="...". */
interface InfoProps { term?: GlossaryTerm | string; text?: ReactNode }

export default function Info({ term, text }: InfoProps) {
  const body = text || (term ? GLOSSARY[term as GlossaryTerm] : null)
  if (!body) return null
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          aria-label="What does this mean?"
          onClick={(e) => e.stopPropagation()}
          className="inline-flex align-middle text-muted-foreground hover:text-foreground focus-visible:text-foreground ml-1 cursor-help"
        >
          <LuInfo className="size-3.5" />
        </button>
      </TooltipTrigger>
      <TooltipContent className="max-w-72 text-xs leading-relaxed">{body}</TooltipContent>
    </Tooltip>
  )
}

/** Label followed by an ⓘ. */
export function Term({ children, term, text }: InfoProps & { children: ReactNode }) {
  return <span className="inline-flex items-center">{children}<Info term={term} text={text} /></span>
}
