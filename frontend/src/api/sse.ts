/**
 * Task 4.11: reads the answer stream of POST /api/conversations/{id}/messages.
 *
 * EventSource cannot send a POST with a JSON body, so the stream is read with
 * fetch() and a reader. The format is standard Server-Sent Events:
 *
 *     event: stage
 *     data: {"stage": "parse", "label": "Understanding your question"}
 *     (blank line)
 *
 * Lines starting with ":" are keep-alive comments (": ping") and are skipped.
 * A network chunk can end in the middle of an event, so text is buffered
 * until a blank line completes the event.
 */
export interface RawEvent {
  event: string
  data: string
}

/** Splits SSE text into events. Keeps the unfinished tail in the returned `rest`. */
export function splitEvents(buffer: string): { events: RawEvent[]; rest: string } {
  const text = buffer.replace(/\r\n?/g, '\n')
  const blocks = text.split('\n\n')
  const rest = blocks.pop() ?? ''
  const events: RawEvent[] = []
  for (const block of blocks) {
    let event = 'message'
    const data: string[] = []
    for (const line of block.split('\n')) {
      if (!line || line.startsWith(':')) continue
      const colon = line.indexOf(':')
      const field = colon === -1 ? line : line.slice(0, colon)
      let value = colon === -1 ? '' : line.slice(colon + 1)
      if (value.startsWith(' ')) value = value.slice(1)
      if (field === 'event') event = value
      else if (field === 'data') data.push(value)
    }
    if (data.length) events.push({ event, data: data.join('\n') })
  }
  return { events, rest }
}

/** Yields each complete event from a streamed response body. */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<RawEvent> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    for (;;) {
      const { value, done } = await reader.read()
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true })
      const { events, rest } = splitEvents(done ? `${buffer}\n\n` : buffer)
      buffer = rest
      yield* events
      if (done) return
    }
  } finally {
    reader.releaseLock()
  }
}
