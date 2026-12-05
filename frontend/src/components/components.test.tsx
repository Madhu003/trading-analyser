import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import ConfirmDialog from './ConfirmDialog'
import DataTable from './DataTable'
import ErrorBoundary from './ErrorBoundary'
import StaleNotice from './StaleNotice'
import StrategyBadge from './StrategyBadge'
import Tabs from './Tabs'

function Boom({ explode }: { explode: boolean }) {
  if (explode) throw new Error('kaboom')
  return <p>all good</p>
}

describe('ErrorBoundary', () => {
  beforeEach(() => vi.spyOn(console, 'error').mockImplementation(() => {}))
  afterEach(() => vi.restoreAllMocks())

  it('shows the error instead of a blank page, and recovers when the route changes', () => {
    const { rerender } = render(<ErrorBoundary resetKey="a"><Boom explode /></ErrorBoundary>)
    expect(screen.getByText('This page hit an error')).toBeInTheDocument()
    expect(screen.getByText('kaboom')).toBeInTheDocument()
    rerender(<ErrorBoundary resetKey="b"><Boom explode={false} /></ErrorBoundary>)
    expect(screen.getByText('all good')).toBeInTheDocument()
  })

  it('"Try again" renders the page again once the problem is gone', async () => {
    const state = { broken: true }
    function Page() {
      if (state.broken) throw new Error('temporarily broken')
      return <p>works again</p>
    }
    render(<ErrorBoundary><Page /></ErrorBoundary>)
    expect(screen.getByText('temporarily broken')).toBeInTheDocument()
    state.broken = false
    await userEvent.click(screen.getByRole('button', { name: /try again/i }))
    expect(screen.getByText('works again')).toBeInTheDocument()
  })
})

describe('StaleNotice', () => {
  it('says what changed and runs on click', async () => {
    const onRun = vi.fn()
    render(<StaleNotice changed={['fast', 'capital']} labels={{ fast: 'fast EMA' }} onRun={onRun} />)
    expect(screen.getByText(/You changed: fast EMA, capital/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /run backtest/i }))
    expect(onRun).toHaveBeenCalledOnce()
  })
  it('renders nothing when nothing changed', () => {
    const { container } = render(<StaleNotice changed={[]} onRun={() => {}} />)
    expect(container).toBeEmptyDOMElement()
  })
})

describe('ConfirmDialog', () => {
  it('confirms or cancels', async () => {
    const onConfirm = vi.fn()
    const onClose = vi.fn()
    render(<ConfirmDialog open={{ title: 'Delete it?', description: 'Gone for good', confirm: 'Delete', onConfirm }} onClose={onClose} />)
    expect(screen.getByText('Delete it?')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Delete' }))
    expect(onConfirm).toHaveBeenCalledOnce()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onClose).toHaveBeenCalled()
  })
  it('is hidden without a request', () => {
    render(<ConfirmDialog open={null} onClose={() => {}} />)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})

describe('StrategyBadge', () => {
  it('shows the short name, or Other', () => {
    render(<><StrategyBadge id="ema" /><StrategyBadge id={null} /></>)
    expect(screen.getByText('EMA')).toBeInTheDocument()
    expect(screen.getByText('Other')).toBeInTheDocument()
  })
})

describe('Tabs', () => {
  it('shows counts and reports the chosen tab', async () => {
    const onChange = vi.fn()
    render(<Tabs value="a" onChange={onChange} items={[{ id: 'a', label: 'All', count: 3 }, { id: 'b', label: 'Open', count: 1 }]} />)
    expect(screen.getByText('3')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('tab', { name: /Open/ }))
    expect(onChange).toHaveBeenCalledWith('b')
  })
})

describe('DataTable', () => {
  const rows = [{ sym: 'TCS', pnl: 50 }, { sym: 'INFY', pnl: -20 }, { sym: 'ITC', pnl: 300 }]
  const columns = [{ key: 'sym', label: 'Stock', align: 'left' as const }, { key: 'pnl', label: 'P&L', render: (r: { pnl: number }) => `₹${r.pnl}` }]

  it('renders rows and sorts by a column', () => {
    render(<DataTable rows={rows} columns={columns} initialSort={{ key: 'pnl', dir: 'desc' }} />)
    const firstCells = () => screen.getAllByRole('row').slice(1).map((r) => r.querySelector('td')?.textContent)
    expect(firstCells()).toEqual(['ITC', 'TCS', 'INFY'])
    fireEvent.click(screen.getByRole('button', { name: /P&L/ }))
    expect(firstCells()).toEqual(['INFY', 'TCS', 'ITC'])
  })
  it('shows the empty message', () => {
    render(<DataTable rows={[]} columns={columns} empty="Nothing yet" />)
    expect(screen.getByText('Nothing yet')).toBeInTheDocument()
  })
  it('reports row clicks', () => {
    const onRowClick = vi.fn()
    render(<DataTable rows={rows} columns={columns} onRowClick={onRowClick} />)
    fireEvent.click(screen.getByText('INFY'))
    expect(onRowClick).toHaveBeenCalledWith(rows[1])
  })
})
