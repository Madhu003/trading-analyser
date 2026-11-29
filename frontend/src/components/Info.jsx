import { LuInfo } from 'react-icons/lu'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { GLOSSARY } from '../glossary'

/** ⓘ with an explanation tooltip. Use term="key" from glossary.js, or text="...". */
export default function Info({ term, text }) {
  const body = text || GLOSSARY[term]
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
export function Term({ children, term, text }) {
  return <span className="inline-flex items-center">{children}<Info term={term} text={text} /></span>
}
