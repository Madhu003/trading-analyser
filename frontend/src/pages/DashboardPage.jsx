import { LuArrowDownRight, LuArrowUpRight, LuChartLine, LuPlay, LuRadar, LuShieldCheck, LuWallet } from 'react-icons/lu'
import { Term } from '../components/Info'
import EquityChart from '../charts/EquityChart'
import { inr, num, pct } from '../format'

function Card({ icon: Icon, title, children, href }) {
  return (
    <a className="card" href={href}>
      <div className="card-head"><Icon aria-hidden /> {title}</div>
      {children}
    </a>
  )
}

export default function DashboardPage({ result, onRun, running }) {
  if (!result) {
    return (
      <section className="panel empty-state">
        <h2>No run yet</h2>
        <p className="muted">Run the scan and backtest to fill the dashboard. Results are saved in the database (backend/db).</p>
        <button className="primary" onClick={onRun} disabled={running}><LuPlay aria-hidden /> {running ? 'Running…' : 'Run now'}</button>
      </section>
    )
  }
  const bt = result.backtest
  const m = bt.summary
  const pf = bt.portfolio
  const t = bt.trust
  const top = result.signals.filter((r) => r.qty > 0).slice(0, 5)

  return (
    <>
      <div className="cards">
        <Card icon={LuRadar} title="Today's 52-week highs" href="#/scanner">
          <div className="big">{result.signals.length}</div>
          <div className="muted small">hit on {result.market_date || '—'} · {result.signals.filter((r) => r.qty > 0).length} affordable</div>
        </Card>
        <Card icon={LuWallet} title={<Term term="net_pnl">Backtest net P&amp;L</Term>} href="#/portfolio">
          <div className={`big ${pf.net_pnl >= 0 ? 'pos' : 'neg'}`}>{inr(pf.net_pnl)}</div>
          <div className="muted small">from {inr(pf.starting_capital)} · {pf.total_trades} trades · {pf.open_trades} open</div>
        </Card>
        <Card icon={LuChartLine} title={<Term term="cagr">Annual return</Term>} href="#/report">
          <div className={`big ${m.cagr_pct >= m.benchmark_cagr_pct ? 'pos' : 'neg'}`}>{pct(m.cagr_pct)}</div>
          <div className="muted small">
            buy &amp; hold {pct(m.benchmark_cagr_pct)}
            {m.cagr_pct >= m.benchmark_cagr_pct ? <LuArrowUpRight className="pos" aria-label="ahead" /> : <LuArrowDownRight className="neg" aria-label="behind" />}
            · max DD {pct(m.max_drawdown_pct)}
          </div>
        </Card>
        <Card icon={LuShieldCheck} title={<Term term="trust_score">Trust score</Term>} href="#/trust">
          <div className="big">{t.score}<span className="muted small">/100</span></div>
          <div className="muted small">{t.verdict}</div>
        </Card>
      </div>

      <section className="panel">
        <div className="chart-head">
          <h2>Top buy candidates</h2>
          <a href="#/scanner" className="btn">Open scanner</a>
        </div>
        {top.length ? (
          <div className="table-wrap"><table>
            <thead><tr><th className="left">Stock</th><th>Price</th><th>Qty</th><th>StopLoss</th><th>Target</th></tr></thead>
            <tbody>
              {top.map((r) => (
                <tr key={r.symbol}>
                  <td className="left"><strong>{r.symbol}</strong> <span className="sub">{r.name}</span></td>
                  <td>{num(r.price)}</td><td>{r.qty}</td>
                  <td className="neg">{num(r.stop_loss)}</td><td className="pos">{num(r.target)}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        ) : <p className="muted">No affordable stock hit a new 52-week high on the last trading day.</p>}
      </section>

      <section className="panel">
        <h2>Backtest equity vs buy &amp; hold</h2>
        <EquityChart curve={bt.equity_curve} />
      </section>
    </>
  )
}
