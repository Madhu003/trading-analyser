import { idToken } from '@/lib/firebase'

/** VITE_API_BASE lets a deployed frontend call a backend on another origin (default: same origin /api). */
const API_BASE = import.meta.env.VITE_API_BASE || '/api'

async function request(path, options = {}) {
  const token = await idToken()
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  })
  const body = await res.json().catch(() => ({}))
  if (!res.ok) {
    if (body.auth_required) {  // app sign-in missing / expired / not allowed
      window.dispatchEvent(new CustomEvent('auth-required', { detail: { status: res.status, message: body.detail } }))
    }
    const err = new Error(body.detail || `HTTP ${res.status}`)
    err.status = res.status
    throw err
  }
  return body
}

const post = (path, data) => request(path, { method: 'POST', body: JSON.stringify(data) })

export const api = {
  settings: () => request('/settings'),
  latest: () => request('/results/latest'),
  run: (overrides) => post('/run', { overrides }),
  upstoxStatus: () => request('/upstox/status'),
  upstoxLogout: () => post('/upstox/logout', {}),
  storageStatus: () => request('/storage/status'),
  runs: () => request('/runs'),
  runById: (id) => request(`/results/${id}`),
  orders: () => request('/orders'),
  toolPositions: () => request('/tool/positions'),
  previewOrder: (order) => post('/orders/preview', order),
  placeOrder: (confirmToken) => post('/orders/place', { confirm_token: confirmToken }),
  broker: {
    overview: () => request('/broker/overview'),
    orders: () => request('/broker/orders'),
    gtt: () => request('/broker/gtt'),
    holdings: () => request('/broker/holdings'),
    positions: () => request('/broker/positions'),
    trades: () => request('/broker/trades'),
    sync: () => post('/broker/sync', {}),
    tally: () => request('/broker/tally'),
  },
  chart: (symbol, tf) => request(`/chart/${encodeURIComponent(symbol)}?tf=${tf}`),
  upstoxLoginUrl: () => request('/upstox/login-url'),
  me: () => request('/me'),
  quotes: (symbols) => request(`/quotes?symbols=${encodeURIComponent(symbols.join(','))}`),
  ema: {
    options: () => request('/ema/options'),
    signal: (settings) => post('/ema/signal', settings),
    backtest: (settings) => post('/ema/backtest', settings),
    latest: () => request('/ema/backtest/latest'),
    optionPositions: () => request('/ema/options/positions'),
    optionPreview: (body) => post('/ema/options/preview', body),
    optionExitPreview: (id) => post(`/ema/options/${id}/exit/preview`, {}),
    optionPlace: (token) => post('/ema/options/place', { confirm_token: token }),
  },
  books: {
    list: (start, end) => request(`/books?${new URLSearchParams(Object.entries({ start, end }).filter(([, v]) => v))}`),
    add: (entry) => post('/books', entry),
    remove: (id) => request(`/books/${id}`, { method: 'DELETE' }),
  },
  tracker: () => request('/tracker'),
  storage: {
    usage: () => request('/storage/usage'),
    clear: (what, keepLatest = false) => post('/storage/clear', { what, keep_latest: keepLatest }),
    deleteRun: (id) => request(`/runs/${id}`, { method: 'DELETE' }),
  },
  push: {
    info: () => request('/push'),
    subscribe: (subscription) => post('/push/subscribe', subscription),
    unsubscribe: (endpoint) => post('/push/unsubscribe', { endpoint }),
    test: () => post('/push/test', {}),
    remindNow: () => post('/push/remind-now', {}),
  },
}
