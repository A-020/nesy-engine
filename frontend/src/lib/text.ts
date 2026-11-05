/** Two letters for an avatar: "Muhammad Qayyum" -> "MQ", "Student" -> "S". */
export function initials(name: string): string {
  const parts = name.split(/\s+/).filter(Boolean)
  return ((parts[0]?.[0] ?? '?') + (parts.length > 1 ? parts.at(-1)![0]! : '')).toUpperCase()
}
