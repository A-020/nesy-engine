/**
 * Task 4.13: the empty chat page ("/"). The message box arrives in Task 4.14;
 * the chat is created when its first message is sent.
 */
import { useMe } from '@/auth/hooks'
import { EXAMPLES } from '@/chats/examples'
import { usePageTitle } from '@/shell/page-title'

export function NewChatPage() {
  usePageTitle('New chat')
  const me = useMe().data

  return (
    <section className="mx-auto flex w-full max-w-2xl flex-1 flex-col justify-center gap-6 p-6">
      <div className="space-y-2">
        <h2 className="text-2xl font-semibold">
          {me ? `Hello, ${me.display_name.split(' ')[0]}.` : 'Hello.'} What would you like to check?
        </h2>
        <p className="text-muted-foreground">
          Describe your web application&rsquo;s weaknesses or ask about an OWASP category, CWE or
          MITRE ATT&amp;CK technique. Every finding comes from the knowledge base and its rules.
        </p>
      </div>
      <ul className="grid gap-3 sm:grid-cols-3" aria-label="Example questions">
        {EXAMPLES.map((e) => (
          <li key={e.kind} className="bg-card rounded-lg border p-4 text-sm">
            <p className="text-muted-foreground mb-1 text-xs font-medium tracking-wide uppercase">{e.kind}</p>
            <p>{e.text}</p>
          </li>
        ))}
      </ul>
    </section>
  )
}
