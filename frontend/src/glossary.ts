// One place for every ⓘ explanation in the app. Keys are used by <Info term="..." />.
export const GLOSSARY: Record<string, string> = {
  // strategy
  '52w_high': 'The highest price of the last 52 weeks (≈252 trading days), not counting today. A stock "hits a new 52-week high" when today’s high goes above it.',
  hit_date: 'The trading day the new 52-week high happened: today while the market is open, otherwise the last working day.',
  breakout: 'Buying a stock when it pushes above its 52-week high. The idea: strong stocks tend to keep going up (momentum).',
  fresh: 'NEW = first new high in the last 5 sessions. Several highs in a row means the move is already running.',
  hits5: 'How many of the last 5 trading days made a new 52-week high.',
  vs_high: 'How far the current price is above (+) or below (−) the previous 52-week high.',
  timeframe: 'Weekly = the LearnApp system: scan every Friday around 3 PM, buy at Friday’s close, review stops weekly. Daily = check every day, buy at the next open.',
  signal_price: 'High: a new high counts if the price touched above the old high at any time in the bar. Close: only if it closed above it (stricter).',
  lookback: 'How many bars make up "52 weeks": 52 weekly bars, or 252 daily bars.',
  tolerance: '0 = only real new highs. 1 = stocks within 1% below their 52-week high also count.',
  universe: 'NIFTY 100: the 100 biggest companies on NSE. Restricting to large, liquid companies avoids illiquid small caps.',

  // sizing
  sizing: 'Fixed ₹ per stock: same rupee amount in every stock (the LearnApp way: ₹5,000 each from ₹1,00,000). % risk: size so that hitting the stop loses a fixed % of capital.',
  capital_per_stock: 'Money put into each stock. Quantity = this amount ÷ share price, rounded down.',
  qty: 'Number of shares to buy = capital per stock ÷ price (rounded down). 0 means one share costs more than the per-stock budget.',
  investment: 'Quantity × price: the money this trade needs.',
  price_gt_budget: 'One share costs more than your capital per stock, so the system can’t buy it. Raise capital per stock to include it.',
  max_positions: 'Most stocks held at once (20 in the LearnApp system). New signals are skipped while the portfolio is full.',
  risk_pct: 'Only for % risk sizing: the % of capital you lose if the stop-loss is hit.',
  cost: 'Brokerage + STT + exchange charges + slippage, charged on every buy and every sell.',

  // exits
  initial_sl: 'Initial stop-loss: entry price − 30%. The most you can lose on the trade (unless the price gaps below it).',
  tsl: 'Trailing stop-loss: the lowest low of the last 10 bars (10 weeks). It moves up as the stock rises and never moves down, locking in profit.',
  stop_loss: 'The stop you actually use = the higher of the initial SL and the trailing SL. Update your GTT to this every Friday.',
  target: 'Profit target: entry + 60% (2× the 30% risk, a 1:2 risk–reward). Sold automatically by the GTT order.',
  target_action: 'Sell at target = GTT OCO exits at +60%. Keep holding = ignore the target and let the trailing stop decide.',
  same_bar: 'If a day touches both the stop and the target, we can’t know which came first. "Stop first" assumes the worse case.',
  time_stop: 'Optionally sell after N calendar days regardless of price. 0 = off.',
  max_loss: 'What you lose (₹) if the StopLoss is hit: quantity × (StopLoss − price).',
  potential_gain: 'What you make (₹) if the target is hit: quantity × (target − price).',
  gtt: 'Good Till Triggered: a standing order at the broker. A GTT OCO holds a stop-loss and a target; when one triggers, the other is cancelled.',

  // portfolio / ledger
  starting_capital: 'Money the backtest starts with.',
  invested_capital: 'Money currently tied up in open trades, at their buy prices.',
  current_cash: 'Cash not invested right now (includes realised profits).',
  market_value: 'Open trades valued at today’s price (CMP).',
  portfolio_value: 'Current cash + market value of open trades.',
  net_pnl: 'Total profit or loss: realised (closed trades) + unrealised (open trades at CMP), after charges.',
  net_return: 'Net PNL ÷ total money deployed across all trades (how your sheet calculates "Net %Returns").',
  return_on_capital: 'Net PNL ÷ starting capital.',
  cmp: 'Current market price: live Upstox price if connected, else the last close.',
  exit_price: 'Price the trade was sold at. For open trades it shows CMP, as in your sheet.',
  days_held: 'Calendar days between entry and exit (or today, if open).',
  bars_held: 'Number of strategy bars held: weeks for the weekly system (AmiBroker counts this way).',
  remarks: 'TGT Hit = sold at target. TSL Hit = trailing stop. SL Hit = initial stop. Open = still held. "(gap)" = the price opened beyond the level, so the fill was worse.',
  charges: 'Brokerage and taxes on the buy and the sell for this trade.',

  // report / trust
  cagr: 'Annual return (CAGR): the yearly growth rate that turns the starting capital into the ending capital.',
  buy_hold: 'Benchmark: buy all the same stocks on day one in equal amounts and never sell. The strategy should beat this to be worth the effort.',
  drawdown: 'Fall from the previous peak of the portfolio. Max drawdown = the worst such fall — the pain you must sit through.',
  exposure: '% of the time / capital actually invested. Low exposure means lots of idle cash.',
  rar: 'Risk-adjusted return: annual return ÷ exposure. What the system would earn if it were fully invested.',
  win_rate: '% of trades that made money.',
  breakeven: 'Win rate needed to break even with this stop and target: 30 ÷ (30 + 60) = 33%.',
  profit_factor: 'Total ₹ won ÷ total ₹ lost. Above 1.5 is solid; below 1 loses money.',
  payoff: 'Average win ÷ average loss.',
  sharpe: 'Return per unit of volatility (annualised). Above 1 is good for a stock strategy.',
  ulcer: 'Ulcer index: depth and length of drawdowns combined. Lower is less painful.',
  recovery: 'Net profit ÷ max drawdown (₹). How many times the worst loss the system earned back.',
  expectancy: 'Average profit per trade, after charges.',
  trust_score: 'Plain-language checks on whether the backtest deserves belief: enough trades, profit factor, win rate vs break-even, beats buy & hold, drawdown, test length.',
  survivorship: 'The test uses today’s NIFTY 100 list, so stocks that dropped out of the index (usually the losers) are missing. Real results would likely be a bit worse.',

  // orders
  live: 'Real orders: Buy and Sell place real orders in your Upstox demat account — only after you confirm each one in the popup.',
  guardrails: 'Checks run on the server before any order: stock is in NIFTY 100, value under the cap, stop < price < target, portfolio not full, not already held, no duplicate in 10 min, price hasn’t moved >2%, daily order limit, market open.',
  tool_position: 'A position opened from this app. The tool tracks its own quantity, buy fill, stop-loss/target GTT and status separately from shares you bought directly in Upstox — even in the same stock — and only ever sells its own shares.',
  tool_status: 'PENDING = GTT placed, buy not filled yet · OPEN = bought, stop-loss/target active · EXITING = sell sent from the tool · CLOSED = stop-loss, target, sold from the tool, or sold outside the tool · CANCELLED = the buy never filled.',
  tool_vs_yours: 'Tool = shares this app bought (and will manage). Yours = shares of the same stock you bought directly in Upstox — the tool never sells these.',
  clear: 'Sell = cancel the tool position’s GTT (stop-loss + target) and market-sell only the tool’s shares — shares you bought directly in Upstox are never touched.',
  database: 'All data — prices, the NIFTY 100 list, every run, every order — is stored in your Supabase (Postgres) database, schema “trading”. The app reads the latest run back from it.',
}

/** A key of GLOSSARY. */
export type GlossaryTerm = keyof typeof GLOSSARY
