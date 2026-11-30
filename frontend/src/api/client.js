async function request(path, options = {}) {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  const body = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`)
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
  upstoxLoginUrl: '/api/upstox/login',
}
