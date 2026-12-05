import { readable } from './OrdersPage'

describe('readable order errors', () => {
  it('shows only the message inside Upstox JSON errors', () => {
    const raw = `ApiException: b'{"status":"error","errors":[{"errorCode":"UDAPI1154","message":"Access to this API is blocked due to static IP restrictions."}]}'`
    expect(readable(raw)).toBe('Access to this API is blocked due to static IP restrictions.')
  })
  it('leaves plain text alone', () => {
    expect(readable('Sent — sync with Upstox')).toBe('Sent — sync with Upstox')
  })
})
