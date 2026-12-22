import { describe, expect, it } from 'vitest'
import type { NotificationChannel } from '../api/types'
import {
  buildChannelCreate,
  buildChannelUpdate,
  channelCountLabel,
  channelFormFrom,
  emptyChannelForm,
  toggleKind,
} from './channels'

const SECRET = 'sekret-podpisu-1234'

const channel: NotificationChannel = {
  id: 3,
  database_id: 1,
  channel_type: 'webhook',
  url_label: 'https://hooks.example.com',
  kinds: ['dqs_below_threshold', 'rule_failed'],
  is_active: true,
  created_at: '2026-12-22T10:00:00',
}

describe('buildChannelCreate', () => {
  it('sends the address, the secret and the kinds as a list in fixed order', () => {
    const values = {
      url: '  https://hooks.example.com/a?b=1 ',
      secret: SECRET,
      kinds: toggleKind(['statistical_outlier'], 'rule_failed', true),
      isActive: false,
    }

    expect(buildChannelCreate(values)).toEqual({
      ok: true,
      payload: {
        url: 'https://hooks.example.com/a?b=1',
        secret: SECRET,
        kinds: ['rule_failed', 'statistical_outlier'],
        is_active: false,
      },
    })
  })

  it('requires an http(s) address, a long enough secret and a kind', () => {
    const valid = { ...emptyChannelForm(), url: 'https://hooks.example.com', secret: SECRET }

    expect(buildChannelCreate({ ...valid, url: '' })).toEqual({ ok: false, error: 'Podaj adres webhooka.' })
    expect(buildChannelCreate({ ...valid, url: 'ftp://hooks.example.com' }).ok).toBe(false)
    expect(buildChannelCreate({ ...valid, secret: '' }).ok).toBe(false)
    expect(buildChannelCreate({ ...valid, secret: 'krótki' })).toEqual({
      ok: false,
      error: 'Sekret musi mieć od 16 do 256 znaków.',
    })
    expect(buildChannelCreate({ ...valid, kinds: [] })).toEqual({
      ok: false,
      error: 'Wybierz co najmniej jeden rodzaj zdarzenia.',
    })
  })

  it('leaves statistical outliers out of a new channel', () => {
    expect(emptyChannelForm().kinds).toEqual(['rule_failed', 'dqs_below_threshold'])
  })
})

describe('buildChannelUpdate', () => {
  it('starts editing with an empty address and secret', () => {
    expect(channelFormFrom(channel)).toEqual({
      url: '',
      secret: '',
      kinds: ['rule_failed', 'dqs_below_threshold'],
      isActive: true,
    })
  })

  it('leaves out an empty secret and address and unchanged fields', () => {
    expect(buildChannelUpdate(channelFormFrom(channel), channel)).toEqual({ ok: true, payload: {} })
  })

  it('sends only the changed fields', () => {
    const values = {
      url: 'https://hooks.example.org/new',
      secret: SECRET,
      kinds: ['statistical_outlier' as const],
      isActive: false,
    }

    expect(buildChannelUpdate(values, channel)).toEqual({
      ok: true,
      payload: { url: 'https://hooks.example.org/new', secret: SECRET, kinds: ['statistical_outlier'], is_active: false },
    })
  })

  it('compares the kinds regardless of their order', () => {
    const values = { ...channelFormFrom(channel), kinds: toggleKind(['rule_failed'], 'dqs_below_threshold', true) }
    expect(buildChannelUpdate(values, channel)).toEqual({ ok: true, payload: {} })
  })

  it('validates a new secret and address', () => {
    expect(buildChannelUpdate({ ...channelFormFrom(channel), secret: 'krótki' }, channel).ok).toBe(false)
    expect(buildChannelUpdate({ ...channelFormFrom(channel), url: 'hooks.example.com' }, channel).ok).toBe(false)
    expect(buildChannelUpdate({ ...channelFormFrom(channel), kinds: [] }, channel).ok).toBe(false)
  })
})

describe('toggleKind', () => {
  it('keeps the fixed order without duplicates', () => {
    expect(toggleKind(['statistical_outlier'], 'rule_failed', true)).toEqual(['rule_failed', 'statistical_outlier'])
    expect(toggleKind(['rule_failed'], 'rule_failed', true)).toEqual(['rule_failed'])
    expect(toggleKind(['rule_failed', 'statistical_outlier'], 'rule_failed', false)).toEqual(['statistical_outlier'])
  })
})

describe('channelCountLabel', () => {
  it('uses the Polish plural', () => {
    expect(channelCountLabel(0)).toBe('0 webhooków')
    expect(channelCountLabel(1)).toBe('1 webhook')
    expect(channelCountLabel(2)).toBe('2 webhooki')
    expect(channelCountLabel(5)).toBe('5 webhooków')
    expect(channelCountLabel(22)).toBe('22 webhooki')
  })
})
