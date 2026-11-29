import { useEffect, useRef, useState } from 'react'
import { LuBan, LuCircleCheck, LuTriangleAlert, LuX } from 'react-icons/lu'
import { api } from '../api/client'
import Info from './Info'
import { inr, num } from '../format'

/**
 * Confirmation popup for a BUY (entry + stop-loss + target in one GTT) or a SELL (clear).
 * Nothing is sent to the broker until the user ticks the acknowledgement and presses Confirm;
 * the server additionally requires the one-time token from the preview.
 */
export default function OrderDialog({ order, onClose, onDone }) {
  const [qty, setQty] = useState(order.qty ?? '')
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState('')
  const [ack, setAck] = useState(false)
  const [typed, setTyped] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(null)
  const [secondsLeft, setSecondsLeft] = useState(0)
  const dialogRef = useRef(null)

  const load = async (q) => {
    setBusy(true)
    setError('')
    setAck(false)
    setTyped('')
    try {
      const p = await api.previewOrder({ ...order, qty: q === '' ? null : Number(q) })
      setPreview(p)
      setSecondsLeft(p.expires_in || 0)
    } catch (e) {
      setError(e.message)
      setPreview(null)
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => { load(qty) }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { dialogRef.current?.showModal?.() }, [])
  useEffect(() => {
    if (!secondsLeft) return undefined
    const t = setTimeout(() => setSecondsLeft((v) => v - 1), 1000)
    return () => clearTimeout(t)
  }, [secondsLeft])

  const live = preview?.mode === 'live'
  const canConfirm = preview?.confirm_token && ack && secondsLeft > 0 && !busy && (!live || typed.trim().toUpperCase() === order.symbol)

  const confirm = async () => {
    setBusy(true)
    setError('')
    try {
      const res = await api.placeOrder(preview.confirm_token)
      setDone(res)
      onDone?.(res)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const p = preview?.plan || {}
  const buy = order.action === 'BUY'

  return (
    <dialog ref={dialogRef} className="dialog" onCancel={onClose} aria-labelledby="order-title">
      <div className="dialog-head">
        <h2 id="order-title">
          {buy ? 'Buy' : 'Sell'} {order.symbol}
          <span className={`badge ${live ? 'neg' : 'warn'}`}>{live ? 'LIVE — real money' : 'PAPER — simulated'}</span>
          <Info term={live ? 'live' : 'paper'} />
        </h2>
        <button className="icon-btn" onClick={onClose} aria-label="Close"><LuX /></button>
      </div>

      {done ? (
        <div className="dialog-body">
          <div className={`alert ${done.status === 'FAILED' ? 'neg' : 'pos'}`}>
            {done.mode === 'paper' ? 'Paper order recorded' : 'Order sent to Upstox'} — status <strong>{done.status}</strong>
            {done.gtt_id && <> · GTT {done.gtt_id}</>}{done.order_id && <> · order {done.order_id}</>}
            <div className="small muted">{done.message}</div>
          </div>
          <div className="dialog-foot"><button className="primary" onClick={onClose}>Done</button></div>
        </div>
      ) : (
        <div className="dialog-body">
          {p.name && <p className="muted">{p.name}</p>}

          <div className="order-grid">
            <label>
              <span>Quantity</span>
              <div className="row">
                <input type="number" min="1" value={qty} onChange={(e) => setQty(e.target.value)} />
                <button onClick={() => load(qty)} disabled={busy}>Re-check</button>
              </div>
            </label>
            <div><span className="muted small">Price (live/last)</span><strong>{inr(p.price)}</strong></div>
            <div><span className="muted small">Order value</span><strong>{inr(p.value)}</strong></div>
            {buy && <>
              <div><span className="muted small">StopLoss <Info term="stop_loss" /></span><strong className="neg">{num(p.stop_loss)}</strong></div>
              <div><span className="muted small">Target <Info term="target" /></span><strong className="pos">{num(p.target)}</strong></div>
              <div><span className="muted small">Max loss</span><strong className="neg">{inr(p.max_loss)}</strong></div>
              <div><span className="muted small">If target hit</span><strong className="pos">{inr(p.potential_gain)}</strong></div>
            </>}
            {!buy && p.avg_price != null && <>
              <div><span className="muted small">Avg buy price</span><strong>{num(p.avg_price)}</strong></div>
              <div><span className="muted small">Estimated P&amp;L</span><strong className={p.pnl_estimate >= 0 ? 'pos' : 'neg'}>{inr(p.pnl_estimate)}</strong></div>
            </>}
          </div>

          {preview?.steps?.length > 0 && (
            <>
              <h3>What will happen <Info term={buy ? 'gtt' : 'clear'} /></h3>
              <ol className="steps">{preview.steps.map((s) => <li key={s}>{s}</li>)}</ol>
            </>
          )}

          {preview && (
            <>
              <h3>Guardrail checks <Info term="guardrails" /></h3>
              <ul className="checks">
                {preview.checks.map((c) => (
                  <li key={c.check} className={c.ok ? '' : c.blocking ? 'neg' : 'warn'}>
                    {c.ok ? <LuCircleCheck className="pos" aria-label="passed" /> : c.blocking
                      ? <LuBan className="neg" aria-label="blocked" /> : <LuTriangleAlert className="warn" aria-label="warning" />} <strong>{c.check}</strong> — {c.detail}
                  </li>
                ))}
              </ul>
            </>
          )}

          {error && <div className="alert neg">{error}</div>}
          {preview?.blocked_by?.length > 0 && (
            <div className="alert neg">Blocked by: {preview.blocked_by.join(', ')}. Fix these to continue.</div>
          )}

          {preview?.confirm_token && (
            <div className="confirm-box">
              <label className="check">
                <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
                I have reviewed the quantity, price, stop-loss and target above{live ? ' and understand this places a REAL order with my money' : ''}.
              </label>
              {live && (
                <label>
                  <span className="small">Type <strong>{order.symbol}</strong> to confirm</span>
                  <input value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
                </label>
              )}
              <p className="small muted">This confirmation expires in {secondsLeft}s{secondsLeft <= 0 ? ' — press Re-check' : ''}.</p>
            </div>
          )}

          <div className="dialog-foot">
            <button onClick={onClose}>Cancel</button>
            <button className={live ? 'danger' : 'primary'} disabled={!canConfirm} onClick={confirm}>
              {busy ? 'Working…' : `Confirm ${buy ? 'buy' : 'sell'}${live ? ' (live)' : ' (paper)'}`}
            </button>
          </div>
        </div>
      )}
    </dialog>
  )
}
