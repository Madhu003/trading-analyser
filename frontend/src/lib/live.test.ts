import { liveFeed, withLive } from './live'

vi.mock('@/lib/firebase', () => ({ idToken: async () => 'tok' }))

function sseResponse(chunks: string[]) {
  const enc = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(c) { chunks.forEach((x) => c.enqueue(enc.encode(x))) },        // left open, like a live stream
  })
  return { ok: true, status: 200, body } as unknown as Response
}

it('reads quotes and order updates from the stream (token in the header, not the URL)', async () => {
  const fetchMock = vi.fn(async () => sseResponse([
    'event: hello\ndata: {"symbols":{"NSE_EQ|INE467B01029":"TCS"},"status":{"market":"open","portfolio":"open"}}\n\n',
    'event: quotes\ndata: {"NSE_EQ|INE467B01029":{"key":"NSE_EQ|INE467B01029","ltp":4012.5,"cp":3990,"ltt":1}}\n\n',
    'event: ord', 'er\ndata: {"update_type":"order","order_id":"9","status":"complete"}\n\n',     // split across chunks
  ]))
  vi.stubGlobal('fetch', fetchMock)
  const updates: unknown[] = []
  const off = liveFeed.onUpdate((u) => updates.push(u))
  const unwatch = liveFeed.watch([], ['TCS'])
  await vi.waitFor(() => expect(liveFeed.quote({ symbol: 'TCS' })?.ltp).toBe(4012.5), { timeout: 2000 })
  await vi.waitFor(() => expect(updates).toEqual([{ update_type: 'order', order_id: '9', status: 'complete' }]))
  const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
  expect(url).toContain('symbols=TCS')
  expect(url).not.toContain('tok')
  expect((init.headers as Record<string, string>).Authorization).toBe('Bearer tok')
  expect(liveFeed.status).toMatchObject({ connected: true, market: 'open' })
  off(); unwatch()
})

it('withLive moves P&L by (live − server price) × qty', () => {
  expect(withLive({ ltp: 100, pnl: 50, qty: 10 }, { key: 'k', ltp: 103, cp: 99, ltt: 1, at: 0 })).toEqual({ ltp: 103, pnl: 80, live: true })
  expect(withLive({ ltp: 100, pnl: 50, qty: 10 }, undefined)).toEqual({ ltp: 100, pnl: 50, live: false })
})
