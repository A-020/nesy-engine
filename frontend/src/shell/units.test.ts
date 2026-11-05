/** Task 4.13: date headings, theme rules and avatar initials. */
import { describe, expect, it } from 'vitest'

import { bucket, groupChats } from '@/chats/group'
import { initials } from '@/lib/text'
import { resolve } from '@/theme/theme'

const now = new Date(2026, 10, 6, 9, 0) // 6 Nov 2026, 9 am local time
const at = (y: number, m: number, d: number, h = 12) => new Date(y, m, d, h).toISOString()

describe('date headings use local calendar days', () => {
  it.each([
    [at(2026, 10, 6, 0), 'Today'],
    [at(2026, 10, 5, 23), 'Yesterday'],
    [at(2026, 10, 1), 'Previous 7 days'],
    [at(2026, 9, 10), 'Previous 30 days'],
    [at(2026, 5, 1), 'Older'],
    [at(2026, 10, 7), 'Today'], // a clock slightly ahead is still today
  ])('%s -> %s', (iso, label) => expect(bucket(iso, now)).toBe(label))

  it('pinned chats get their own heading and the order is kept', () => {
    const c = (id: string, d: string, pinned = false) =>
      ({ id, title: id, pinned, created_at: d, updated_at: d })
    const groups = groupChats([c('p', at(2026, 1, 1), true), c('a', at(2026, 10, 6)), c('b', at(2026, 10, 6)),
                               c('z', at(2025, 1, 1))], now)
    expect(groups.map((g) => [g.label, g.items.map((i) => i.id)])).toEqual([
      ['Pinned', ['p']], ['Today', ['a', 'b']], ['Older', ['z']]])
  })
})

describe('theme', () => {
  it('system follows the operating system', () => {
    expect(resolve('system', true)).toBe('dark')
    expect(resolve('system', false)).toBe('light')
    expect(resolve('dark', false)).toBe('dark')
    expect(resolve('light', true)).toBe('light')
  })
})

describe('initials', () => {
  it.each([['Muhammad Qayyum', 'MQ'], ['Student', 'S'], ['  ali  bin  abu ', 'AA'], ['', '?']])(
    '%s -> %s', (name, out) => expect(initials(name)).toBe(out))
})
