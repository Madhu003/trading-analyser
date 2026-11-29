async function request(path, options = {}) {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  const body = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`)
  return body
}

export const api = {
  settings: () => request('/settings'),
  latest: () => request('/results/latest'),
  run: (overrides, pushSheets) =>
    request('/run', { method: 'POST', body: JSON.stringify({ overrides, push_sheets: pushSheets }) }),
  upstoxStatus: () => request('/upstox/status'),
  upstoxLoginUrl: '/api/upstox/login',
}
