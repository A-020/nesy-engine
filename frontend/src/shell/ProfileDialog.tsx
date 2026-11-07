/**
 * Task 4.19c: edit your profile (display name). Opened from the account menu and rendered
 * outside it, so focus moves into the dialog and back (as the chat dialogs, Task 4.13).
 * The rule is the server's (api/schemas.py ProfileUpdate): 1 to 80 characters, spaces
 * collapsed. Email and role cannot be changed here; the dialog says so.
 */
import { useState } from 'react'
import type { FormEvent } from 'react'
import { toast } from 'sonner'

import { isApiError } from '@/api'
import type { User } from '@/api'
import { useUpdateProfile } from '@/auth/hooks'
import { NAME_MAX, normaliseName } from '@/auth/validation'
import { FormField } from '@/components/form-field'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'

export function ProfileDialog({ user, open, onClose }: { user: User; open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        {/* A fresh form each time it opens, so it starts from the current name. */}
        {open && <ProfileForm user={user} onClose={onClose} />}
      </DialogContent>
    </Dialog>
  )
}

function ProfileForm({ user, onClose }: { user: User; onClose: () => void }) {
  const update = useUpdateProfile()
  const [name, setName] = useState(user.display_name)
  const [error, setError] = useState<string>()

  async function submit(e: FormEvent) {
    e.preventDefault()
    const clean = normaliseName(name)
    if (!clean) return setError('Enter your name.')
    if (clean.length > NAME_MAX) return setError(`Use at most ${NAME_MAX} characters.`)
    if (clean === user.display_name) return onClose()
    try {
      await update.mutateAsync(clean)
      toast.success('Your name is saved.')
      onClose()
    } catch (err) {
      setError(isApiError(err)
        ? (err.fieldErrors.find((f) => f.field === 'display_name')?.message ?? err.message)
        : 'Your name could not be saved.')
    }
  }

  return (
    <form onSubmit={submit} noValidate className="grid gap-4">
      <DialogHeader>
        <DialogTitle>Edit profile</DialogTitle>
        <DialogDescription>Your name is shown in the greeting and the account menu.</DialogDescription>
      </DialogHeader>
      <FormField id="profile-name" label="Display name" value={name} maxLength={NAME_MAX} autoFocus
                 autoComplete="name"
                 onChange={(e) => { setName(e.target.value); setError(undefined) }} error={error} />
      <dl className="text-muted-foreground grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
        <dt>Email</dt><dd className="text-foreground truncate">{user.email}</dd>
        <dt>Role</dt><dd className="text-foreground">{user.role === 'admin' ? 'Administrator' : 'User'}</dd>
      </dl>
      <DialogFooter>
        <DialogClose asChild>
          <Button type="button" variant="outline">Cancel</Button>
        </DialogClose>
        <Button type="submit" disabled={update.isPending}>{update.isPending ? 'Saving...' : 'Save'}</Button>
      </DialogFooter>
    </form>
  )
}
