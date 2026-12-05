import { vi } from 'vitest'

vi.mock('@/lib/firebase', () => ({ idToken: async () => 'test-token' }))

import { api, AUTH_REQUIRED_EVENT } from './client'

const respond = (status: number, body: unknown) =>
  vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body } as Response)

describe('api client', () => {
  afterEach(() => vi.restoreAllMocks())

  it('sends the sign-in token and returns the JSON', async () => {
    const fetchMock = respond(200, { mode: 'live' })
    vi.stubGlobal('fetch', fetchMock)
    await expect(api.trading.state()).resolves.toEqual({ mode: 'live' })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/trading')
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer test-token')
  })

  it('posts JSON bodies', async () => {
    const fetchMock = respond(200, {})
    vi.stubGlobal('fetch', fetchMock)
    await api.trading.setMode('paper')
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: 'POST', body: JSON.stringify({ mode: 'paper' }) })
  })

  it('throws an error carrying the backend message and status', async () => {
    vi.stubGlobal('fetch', respond(422, { detail: 'mode must be live or paper' }))
    await expect(api.trading.setMode('paper')).rejects.toMatchObject({ message: 'mode must be live or paper', status: 422 })
  })

  it('joins FastAPI validation errors', async () => {
    vi.stubGlobal('fetch', respond(422, { detail: [{ msg: 'field required' }, { msg: 'bad value' }] }))
    await expect(api.books.list()).rejects.toThrow('field required; bad value')
  })

  it('tells the app when the sign-in is gone', async () => {
    vi.stubGlobal('fetch', respond(401, { detail: 'Sign in first', auth_required: true }))
    const heard = vi.fn()
    window.addEventListener(AUTH_REQUIRED_EVENT, heard)
    await expect(api.me()).rejects.toThrow('Sign in first')
    expect(heard).toHaveBeenCalledTimes(1)
    window.removeEventListener(AUTH_REQUIRED_EVENT, heard)
  })

  it('builds query strings without blanks', async () => {
    const fetchMock = respond(200, {})
    vi.stubGlobal('fetch', fetchMock)
    await api.books.list('2026-12-01', null, 'paper')
    expect(fetchMock.mock.calls[0][0]).toBe('/api/books?start=2026-12-01&mode=paper')
  })
})
