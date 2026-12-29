import { describe, expect, it } from 'vitest'
import { authEnabled, authMisconfigured, createSessionToken, makeThrottle, passwordMatches, verifySessionToken } from './auth'

const SECRET = 's'.repeat(40)
const env = { DASHBOARD_PASSWORD: 'correct horse', DASHBOARD_SESSION_SECRET: SECRET }

describe('dashboard auth', () => {
  it('is off without a password and fails closed with a missing or short secret', async () => {
    expect(authEnabled({})).toBe(false)
    expect(authMisconfigured({ DASHBOARD_PASSWORD: 'x' })).toBe(true)
    expect(authMisconfigured({ DASHBOARD_PASSWORD: 'x', DASHBOARD_SESSION_SECRET: 'short' })).toBe(true)
    expect(authMisconfigured(env)).toBe(false)
    expect(await createSessionToken({ DASHBOARD_PASSWORD: 'x' })).toBeNull()
    expect(await passwordMatches('x', { DASHBOARD_PASSWORD: 'x' })).toBe(false)
  })

  it('checks the password in constant-time style and rejects wrong, empty and prefix inputs', async () => {
    expect(await passwordMatches('correct horse', env)).toBe(true)
    for (const bad of ['', 'correct', 'correct horse ', 'CORRECT HORSE', 'x'.repeat(5000)]) expect(await passwordMatches(bad, env)).toBe(false)
  })

  it('accepts a fresh signed token and rejects expired, tampered, malformed and wrong-secret ones', async () => {
    const now = 1_800_000_000_000
    const t = (await createSessionToken(env, now))!
    expect(await verifySessionToken(t, env, now + 1000)).toBe(true)
    expect(await verifySessionToken(t, env, now + 13 * 3600 * 1000)).toBe(false) // past the 12 h ttl
    const [exp, sig] = t.split('.')
    expect(await verifySessionToken(`${Number(exp) + 99999999}.${sig}`, env, now)).toBe(false) // extended expiry
    expect(await verifySessionToken(`${exp}.${'0'.repeat(64)}`, env, now)).toBe(false)
    for (const bad of [undefined, '', 'abc', `${exp}`, `${exp}.${sig}.extra`, `x.${sig}`]) expect(await verifySessionToken(bad, env, now)).toBe(false)
    expect(await verifySessionToken(t, { ...env, DASHBOARD_SESSION_SECRET: 'o'.repeat(40) }, now)).toBe(false)
  })

  it('throttles repeated failures per client and forgives after the window or a success', () => {
    const th = makeThrottle(3, 60_000)
    for (let i = 0; i < 3; i++) th.fail('a', 1000 + i)
    expect(th.blocked('a', 2000)).toBe(true)
    expect(th.blocked('b', 2000)).toBe(false)
    expect(th.blocked('a', 1000 + 61_000)).toBe(false)
    th.fail('a', 70_000); th.clear('a')
    expect(th.blocked('a', 70_001)).toBe(false)
  })
})
