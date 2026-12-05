import { b64ToBytes } from './push'

describe('b64ToBytes', () => {
  it('decodes base64url without padding (VAPID keys)', () => {
    expect(Array.from(b64ToBytes('AQID'))).toEqual([1, 2, 3])
    expect(Array.from(b64ToBytes('-_8'))).toEqual([251, 255])
  })
  it('gives the 65-byte uncompressed point of a public key', () => {
    const key = 'BEM8wc2wGMz505b1oX24PegkWHMvIJTopyynMsQ3ldXbKRRYWj828cnDZaZaqmhceTCZN_w65PFnLxosbF0UcAc'
    const bytes = b64ToBytes(key)
    expect(bytes.length).toBe(65)
    expect(bytes[0]).toBe(4)
  })
})
