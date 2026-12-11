import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { TooltipProvider } from '@/components/ui/tooltip'
import Info, { Term } from './Info'

function touchScreen(on: boolean) {
  const real = window.matchMedia
  window.matchMedia = ((q: string) => ({ ...real(q), matches: on && q.includes('hover: none') })) as typeof window.matchMedia
  return () => { window.matchMedia = real }
}

describe('Info (ⓘ)', () => {
  it('on a phone, a tap opens a popup with the explanation and does not reach the row behind it', async () => {
    const undo = touchScreen(true)
    const rowClick = vi.fn()
    render(<div onClick={rowClick}><Term term="initial_sl">Initial SL</Term></div>)
    await userEvent.click(screen.getByRole('button', { name: 'What does this mean?' }))
    const dlg = screen.getByRole('dialog')
    expect(dlg).toHaveTextContent('Initial SL')
    expect(dlg).toHaveTextContent('entry price − 30%')
    await userEvent.click(screen.getByRole('button', { name: 'Got it' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(rowClick).not.toHaveBeenCalled()
    undo()
  })

  it('takes the popup title from the label it sits in', async () => {
    const undo = touchScreen(true)
    render(<label>Quantity sizing<Info term="sizing" /></label>)
    await userEvent.click(screen.getByRole('button', { name: 'What does this mean?' }))
    expect(screen.getByRole('heading', { name: /Quantity sizing/ })).toBeInTheDocument()
    undo()
  })

  it('on a desktop it stays a hover tooltip', () => {
    const undo = touchScreen(false)
    render(<TooltipProvider><Info text="hello" /></TooltipProvider>)
    expect(screen.getByRole('button', { name: 'What does this mean?' })).toHaveClass('cursor-help')
    undo()
  })
})
