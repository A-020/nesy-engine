/**
 * Task 4.13: sidebar headings. The server's order is kept; the items are only
 * split under headings by the user's local date: Pinned, Today, Yesterday,
 * Previous 7 days, Previous 30 days, Older.
 */
import type { Conversation } from '@/api'

export interface ChatGroup {
  label: string
  items: Conversation[]
}

const DAY = 24 * 60 * 60 * 1000

function startOfDay(d: Date): number {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
}

export function bucket(updatedAt: string, now: Date): string {
  const age = Math.floor((startOfDay(now) - startOfDay(new Date(updatedAt))) / DAY)
  if (age <= 0) return 'Today'
  if (age === 1) return 'Yesterday'
  if (age < 7) return 'Previous 7 days'
  if (age < 30) return 'Previous 30 days'
  return 'Older'
}

export function groupChats(items: Conversation[], now = new Date()): ChatGroup[] {
  const groups: ChatGroup[] = []
  for (const chat of items) {
    const label = chat.pinned ? 'Pinned' : bucket(chat.updated_at, now)
    const last = groups.at(-1)
    if (last && last.label === label) last.items.push(chat)
    else groups.push({ label, items: [chat] })
  }
  return groups
}
