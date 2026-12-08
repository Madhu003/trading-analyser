import { LuLoaderCircle, LuPlay } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Separator } from '@/components/ui/separator'
import Info from './Info'

import type { ReactNode } from 'react'
import type { BreakoutSettings } from '@/types/api'

interface NumberField { key: keyof BreakoutSettings & string; label: string; term: string; step: number; show?: (v: BreakoutSettings) => boolean }

const NUMBERS: Record<string, NumberField[]> = {
  'Money & sizing': [
    { key: 'capital', label: 'Starting capital (₹)', term: 'starting_capital', step: 10000 },
    { key: 'capital_per_stock', label: 'Capital per stock (₹)', term: 'capital_per_stock', step: 1000, show: (v) => v.sizing_mode === 'fixed_amount' },
    { key: 'risk_per_trade_pct', label: 'Risk per trade %', term: 'risk_pct', step: 0.5, show: (v) => v.sizing_mode === 'risk_pct' },
    { key: 'max_position_pct', label: 'Max in one stock %', term: 'sizing', step: 1, show: (v) => v.sizing_mode === 'risk_pct' },
    { key: 'max_open_positions', label: 'Max open positions', term: 'max_positions', step: 1 },
    { key: 'cost_per_side_pct', label: 'Cost per side %', term: 'cost', step: 0.05 },
  ],
  'Entry & exit': [
    { key: 'stop_loss_pct', label: 'Initial stop loss %', term: 'initial_sl', step: 1, show: (v) => !v.atr_stop_mult },
    { key: 'atr_stop_mult', label: 'Stop = N × ATR (0 = use %)', term: 'atr_stop', step: 0.5 },
    { key: 'target_pct', label: 'Target %', term: 'target', step: 1, show: (v) => v.target_action === 'exit' },
    { key: 'trail_bars', label: 'Trailing SL bars (0 = off)', term: 'tsl', step: 1, show: (v) => (v.trail_mode ?? 'low') === 'low' },
    { key: 'trail_ema_days', label: 'Exit below EMA (days)', term: 'trail_ema', step: 5, show: (v) => v.trail_mode === 'ema' },
    { key: 'trail_pct', label: 'Trail % from peak', term: 'trail_pct', step: 1, show: (v) => v.trail_mode === 'pct' },
    { key: 'lookback_bars', label: '52W lookback (bars)', term: 'lookback', step: 1 },
    { key: 'near_high_tolerance_pct', label: 'Within % of high', term: 'tolerance', step: 0.5 },
    { key: 'time_stop_days', label: 'Time stop days (0 = off)', term: 'time_stop', step: 5 },
    { key: 'time_stop_min_gain_pct', label: 'Time stop: keep if up ≥ % (blank = always sell)', term: 'time_stop_gain', step: 1, show: (v) => Number(v.time_stop_days) > 0 },
  ],
  'Entry filters': [
    { key: 'min_volume_ratio', label: 'Breakout volume ≥ × average (0 = off)', term: 'volume_ratio', step: 0.25 },
    { key: 'volume_avg_bars', label: 'Average volume over (bars)', term: 'volume_ratio', step: 1, show: (v) => Number(v.min_volume_ratio) > 0 },
    { key: 'market_ema_days', label: 'Market above its EMA (days)', term: 'market_ema', step: 10, show: (v) => (v.market_filter ?? 'off') !== 'off' },
    { key: 'min_price', label: 'Min price ₹ (0 = off)', term: 'min_price', step: 10 },
    { key: 'min_turnover_cr', label: 'Min daily turnover ₹ Cr (0 = off)', term: 'min_turnover', step: 1 },
  ],
}

/** Rule sets that can be applied with one click (the backtest comparison is in the README). */
const LEARNAPP: Partial<BreakoutSettings> = {
  stop_loss_pct: 30, target_pct: 60, target_action: 'exit', trail_mode: 'low', trail_bars: 10, atr_stop_mult: 0,
  market_filter: 'off', trend_filter: false, min_volume_ratio: 0, signal_price: 'high', time_stop_days: 0, time_stop_min_gain_pct: null,
}
const PRESETS: { id: string; label: string; hint: string; values: Partial<BreakoutSettings> }[] = [
  { id: 'learnapp', label: 'LearnApp original', hint: 'SL 30%, target 60%, trailing = 10-week low', values: LEARNAPP },
  { id: 'ema50', label: 'Best tested: EMA-50 exit', hint: 'Same entries, no fixed target, sell on a weekly close below the 50-day EMA',
    values: { ...LEARNAPP, target_action: 'hold', trail_mode: 'ema', trail_ema_days: 50 } },
  { id: 'strict', label: 'Strict filters', hint: 'NIFTY 50 > 200-EMA, close breakout on 1.5× volume, stage-2 trend, EMA-50 exit, 20-day time stop',
    values: { ...LEARNAPP, target_action: 'hold', trail_mode: 'ema', trail_ema_days: 50, market_filter: 'nifty50', market_ema_days: 200,
      signal_price: 'close', min_volume_ratio: 1.5, volume_avg_bars: 20, trend_filter: true, time_stop_days: 20, time_stop_min_gain_pct: 3 } },
]

function Field({ label, term, children, className = '' }: { label: ReactNode; term?: string; children: ReactNode; className?: string }) {
  return (
    <div className={`space-y-1.5 ${className}`}>
      <Label className="flex items-center text-xs font-normal text-muted-foreground">{label}<Info term={term} /></Label>
      {children}
    </div>
  )
}

function Choice({ label, term, value, onChange, options }: { label: ReactNode; term?: string; value: string; onChange: (v: string) => void; options: [string, string][] }) {
  return (
    <Field label={label} term={term}>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
        <SelectContent>{options.map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}</SelectContent>
      </Select>
    </Field>
  )
}

interface SettingsPanelProps { values: BreakoutSettings | null; onChange: (v: BreakoutSettings) => void; onRun: () => void; running: boolean }

export default function SettingsPanel({ values, onChange, onRun, running }: SettingsPanelProps) {
  if (!values) return null
  const set = <K extends keyof BreakoutSettings>(k: K, v: BreakoutSettings[K]) => onChange({ ...values, [k]: v })
  const grid = 'grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4'

  return (
    <Card>
      <CardHeader>
        <CardTitle>Strategy settings</CardTitle>
        <CardDescription>Defaults come from <code>backend/config.yaml</code>; changes here apply to the next run only.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-muted-foreground">Rule sets:</span>
          {PRESETS.map((p) => (
            <Button key={p.id} size="xs" variant="outline" title={p.hint} onClick={() => onChange({ ...values, ...p.values } as BreakoutSettings)}>{p.label}</Button>
          ))}
        </div>
        <div className={grid}>
          <Choice label="Quantity sizing" term="sizing" value={values.sizing_mode} onChange={(v) => set('sizing_mode', v as BreakoutSettings['sizing_mode'])}
            options={[['fixed_amount', 'Fixed ₹ per stock'], ['risk_pct', '% of capital at risk']]} />
          <Choice label="Timeframe" term="timeframe" value={values.timeframe}
            onChange={(v) => onChange({ ...values, timeframe: v as BreakoutSettings['timeframe'], lookback_bars: v === 'weekly' ? 52 : 252 })}
            options={[['weekly', 'Weekly — scan Friday 3 PM'], ['daily', 'Daily']]} />
          <Choice label="New high means" term="signal_price" value={values.signal_price} onChange={(v) => set('signal_price', v as BreakoutSettings['signal_price'])}
            options={[['high', "Bar's high crosses prior range"], ['close', 'Bar closes above prior high']]} />
          <Choice label="When target is hit" term="target_action" value={values.target_action} onChange={(v) => set('target_action', v as BreakoutSettings['target_action'])}
            options={[['exit', 'Sell at target (GTT OCO)'], ['hold', 'No target — let the trailing exit decide']]} />
          <Choice label="Trailing exit" term="trail_mode" value={values.trail_mode ?? 'low'} onChange={(v) => set('trail_mode', v as BreakoutSettings['trail_mode'])}
            options={[['low', 'Lowest low of N bars'], ['ema', 'Close below N-day EMA'], ['pct', '% below the peak']]} />
          <Choice label="Market filter" term="market_filter" value={values.market_filter ?? 'off'} onChange={(v) => set('market_filter', v as BreakoutSettings['market_filter'])}
            options={[['off', 'Off'], ['nifty50', 'NIFTY 50 above its EMA'], ['universe', 'The stocks’ index above its EMA']]} />
          <Choice label="Trend filter" term="trend_filter" value={values.trend_filter ? 'on' : 'off'} onChange={(v) => set('trend_filter', v === 'on')}
            options={[['off', 'Off'], ['on', 'Stage 2: SMA50 > 150 > 200']]} />
        </div>
        {Object.entries(NUMBERS).map(([group, fields]) => (
          <div key={group} className="space-y-3">
            <Separator />
            <h3 className="text-sm font-medium">{group}</h3>
            <div className={grid}>
              {fields.filter((f) => !f.show || f.show(values)).map((f) => (
                <Field key={f.key} label={f.label} term={f.term}>
                  <Input type="number" step={f.step} value={(values[f.key] as number | string | undefined) ?? ''}
                    onChange={(e) => set(f.key, e.target.value === '' ? '' : Number(e.target.value))} />
                </Field>
              ))}
            </div>
          </div>
        ))}
        <div className="space-y-3">
          <Separator />
          <h3 className="text-sm font-medium">Backtest & data</h3>
          <div className={grid}>
            <Field label="Backtest from"><Input type="date" value={values.backtest_start} onChange={(e) => set('backtest_start', e.target.value)} /></Field>
            <Field label="Backtest to (blank = today)"><Input type="date" value={values.backtest_end} onChange={(e) => set('backtest_end', e.target.value)} /></Field>
            <Choice label="If SL & target hit same day" term="same_bar" value={values.same_bar_rule} onChange={(v) => set('same_bar_rule', v as BreakoutSettings['same_bar_rule'])}
              options={[['stop_first', 'Assume stop first (safer)'], ['target_first', 'Assume target first']]} />
            <Choice label="Price data" value={values.data_source} onChange={(v) => set('data_source', v as BreakoutSettings['data_source'])}
              options={[['upstox', 'Upstox'], ['dummy', 'Fake data (testing)']]} />
            <Field label="Only these symbols (blank = all NIFTY 100)" term="universe" className="sm:col-span-2 lg:col-span-3 xl:col-span-4">
              <Input value={(values.symbols || []).join(', ')} placeholder="e.g. TCS, INFY, RELIANCE"
                onChange={(e) => set('symbols', e.target.value.split(',').map((x) => x.trim()).filter(Boolean))} />
            </Field>
          </div>
        </div>
      </CardContent>
      <CardFooter className="flex flex-wrap justify-between gap-2 border-t">
        <p className="text-xs text-muted-foreground">Every run is saved in the database. Order limits live in config.yaml.</p>
        <Button onClick={onRun} disabled={running}>
          {running ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} {running ? 'Running…' : 'Run scan + backtest'}
        </Button>
      </CardFooter>
    </Card>
  )
}
