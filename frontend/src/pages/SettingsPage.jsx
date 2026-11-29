import { useEffect, useState } from 'react'
import { LuCircleCheck, LuExternalLink, LuLogIn, LuTriangleAlert } from 'react-icons/lu'
import { api } from '../api/client'
import Info from '../components/Info'
import SettingsPanel from '../components/SettingsPanel'

export default function SettingsPage({ settings, setSettings, onRun, running, upstox }) {
  const [storage, setStorage] = useState(null)
  useEffect(() => { api.storageStatus().then(setStorage).catch(() => {}) }, [])

  return (
    <>
      <SettingsPanel values={settings} onChange={setSettings} onRun={onRun} running={running} />

      <section className="panel">
        <h2>Google Sheet database <Info term="sheet_db" /></h2>
        {!storage ? <p className="muted">Checking…</p> : storage.connected ? (
          <p><LuCircleCheck className="pos" aria-hidden /> Connected — every run, the NIFTY 100 list and all orders are saved there.{' '}
            <a href={storage.sheet_url} target="_blank" rel="noreferrer">Open sheet <LuExternalLink aria-hidden /></a></p>
        ) : (
          <div>
            <p className="warn"><LuTriangleAlert aria-hidden /> Not connected: {storage.error}</p>
            <ol className="steps">
              <li>Google Cloud console → enable <strong>Google Sheets API</strong>.</li>
              <li>IAM → Service accounts → create one → Keys → Add key → JSON.</li>
              <li>Save it as <code>backend/google_credentials.json</code> (or set <code>GOOGLE_CREDENTIALS_FILE</code> in <code>backend/.env</code>).</li>
              <li>Open the sheet → Share → add {storage.service_account ? <code>{storage.service_account}</code> : 'the service account’s client_email'} as <strong>Editor</strong>.</li>
            </ol>
            {storage.sheet_url && <a href={storage.sheet_url} target="_blank" rel="noreferrer">Open the sheet <LuExternalLink aria-hidden /></a>}
          </div>
        )}
      </section>

      <section className="panel">
        <h2>Upstox</h2>
        {upstox?.connected ? (
          <p><LuCircleCheck className="pos" aria-hidden /> Logged in as {upstox.user_name}. Tokens expire daily around 3:30 AM IST.</p>
        ) : (
          <p>
            {upstox?.error || 'Not logged in.'}{' '}
            <a className="btn" href={api.upstoxLoginUrl}><LuLogIn aria-hidden /> Connect Upstox</a>
          </p>
        )}
      </section>
    </>
  )
}
