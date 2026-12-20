import { describe, expect, it } from 'vitest'
import { resolveSelectedId } from './connectionSelection'

const connections = [{ id: 3 }, { id: 7 }, { id: 9 }]

describe('resolveSelectedId', () => {
  it('keeps the stored source when it still exists', () => {
    expect(resolveSelectedId(connections, 7)).toBe(7)
  })

  it('falls back to the first source when the stored one was deleted', () => {
    expect(resolveSelectedId(connections, 5)).toBe(3)
  })

  it('selects the first source when nothing is stored', () => {
    expect(resolveSelectedId(connections, null)).toBe(3)
  })

  it('returns null when there are no sources', () => {
    expect(resolveSelectedId([], 7)).toBeNull()
    expect(resolveSelectedId([], null)).toBeNull()
  })
})
