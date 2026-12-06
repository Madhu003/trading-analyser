import { LuLoaderCircle, LuRotateCcw } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { systemHref } from '../app/nav'
import EmaSettingsForm, { useEmaSettings } from '../components/EmaSettingsForm'
import Section from '../components/Section'
import { UpstoxError } from '../components/UpstoxConnect'

const RULES: [string, string][] = [
  ['Signal', 'The fast EMA (9) crossing above the slow EMA (21) on a closed candle is bullish; crossing below is bearish. A candle still forming never counts.'],
  ['Stocks', 'Bought as intraday shares on a bullish crossover and sold on the next bearish one, at the stop-loss / target, or before the close. Never sold short.'],
  ['Indices', 'Traded with options: a call (CE) on a bullish crossover, a put (PE) on a bearish one. When the signal flips, the old option is sold and the other one bought.'],
  ['Intraday', 'Everything is closed before 3:30 PM — the Autopilot sells at your square-off time, and Upstox squares off intraday positions itself near 3:15 PM.'],
  ['By hand', 'On Today, every order opens a confirmation with the exact price, money and checks. Nothing is sent until you tick the box and press the button.'],
  ['Autopilot', 'A day plan with a budget, stocks and limits. You confirm the plan once; then it buys and sells by itself until the square-off time, the loss limit, or you stop it.'],
]

export default function EmaRulesPage() {
  const { settings, update, reset, options, optionsError } = useEmaSettings()
  if (optionsError) return <UpstoxError error={optionsError} />
  return (
    <div className="space-y-4">
      <Section title="How the 9/21 EMA system trades" description="An intraday trend-following system.">
        <dl className="grid gap-3 sm:grid-cols-2">
          {RULES.map(([k, v]) => (
            <div key={k} className="rounded-lg border bg-muted/30 p-3">
              <dt className="text-sm font-medium">{k}</dt>
              <dd className="text-sm text-muted-foreground">{v}</dd>
            </div>
          ))}
        </dl>
      </Section>
      <Section title="Settings" description="Used by Today and Backtest (kept in this browser). The Autopilot has its own settings in its day plan."
        actions={<Button size="sm" variant="ghost" onClick={reset}><LuRotateCcw /> Defaults</Button>}>
        {settings ? <EmaSettingsForm settings={settings} update={update} options={options} />
          : <div className="flex justify-center p-6 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>}
        <p className="mt-3 text-sm"><a className="text-primary underline-offset-4 hover:underline" href={systemHref('ema', 'backtest')}>Run a backtest with these settings →</a></p>
      </Section>
    </div>
  )
}
