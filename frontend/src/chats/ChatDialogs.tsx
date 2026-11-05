/**
 * Task 4.13: rename and delete a chat.
 *
 * Both dialogs are opened from the chat's menu but rendered outside it, so
 * focus moves into the dialog and back to the chat afterwards (Radix).
 */
import { useState } from 'react'
import type { FormEvent } from 'react'
import { toast } from 'sonner'

import type { Conversation } from '@/api'
import { FormField } from '@/components/form-field'
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { useDeleteChat, useRenameChat } from './hooks'

export const TITLE_MAX = 120 // api/schemas.py ConversationUpdate

export type ChatAction = { kind: 'rename' | 'delete'; chat: Conversation } | null

export function RenameDialog({ chat, onClose }: { chat: Conversation | null; onClose: () => void }) {
  return (
    <Dialog open={!!chat} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        {/* A new form for each chat, so its state starts from that chat's title. */}
        {chat && <RenameForm key={chat.id} chat={chat} onClose={onClose} />}
      </DialogContent>
    </Dialog>
  )
}

function RenameForm({ chat, onClose }: { chat: Conversation; onClose: () => void }) {
  const rename = useRenameChat()
  const [title, setTitle] = useState(chat.title)
  const [error, setError] = useState<string>()

  async function submit(e: FormEvent) {
    e.preventDefault()
    const clean = title.split(/\s+/).filter(Boolean).join(' ')
    if (!clean) return setError('Enter a title.')
    if (clean.length > TITLE_MAX) return setError(`Use at most ${TITLE_MAX} characters.`)
    if (clean === chat.title) return onClose()
    try {
      await rename.mutateAsync({ id: chat.id, title: clean })
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The chat could not be renamed.')
    }
  }

  return (
    <form onSubmit={submit} noValidate className="grid gap-4">
      <DialogHeader>
        <DialogTitle>Rename chat</DialogTitle>
        <DialogDescription>The new title is shown in the sidebar and in search.</DialogDescription>
      </DialogHeader>
      <FormField id="chat-title" label="Title" value={title} maxLength={TITLE_MAX} autoFocus
                 onChange={(e) => { setTitle(e.target.value); setError(undefined) }} error={error} />
      <DialogFooter>
        <DialogClose asChild>
          <Button type="button" variant="outline">Cancel</Button>
        </DialogClose>
        <Button type="submit" disabled={rename.isPending}>
          {rename.isPending ? 'Saving...' : 'Save'}
        </Button>
      </DialogFooter>
    </form>
  )
}

export function DeleteDialog({ chat, onClose, onDeleted }: {
  chat: Conversation | null
  onClose: () => void
  onDeleted: (id: string) => void
}) {
  const del = useDeleteChat()

  async function confirm() {
    if (!chat) return
    try {
      await del.mutateAsync(chat.id)
      onDeleted(chat.id)
      toast.success('Chat deleted')
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'The chat could not be deleted.')
    } finally {
      onClose()
    }
  }

  return (
    <AlertDialog open={!!chat} onOpenChange={(open) => !open && onClose()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete this chat?</AlertDialogTitle>
          <AlertDialogDescription>
            &ldquo;{chat?.title}&rdquo; and its messages will be removed from your history. This
            cannot be undone. The reasoning records of its answers (each question and the
            engine&rsquo;s result) are kept for the project evaluation.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction variant="destructive" disabled={del.isPending}
                             onClick={(e) => { e.preventDefault(); void confirm() }}>
            {del.isPending ? 'Deleting...' : 'Delete'}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
