/**
 * Task 4.19c: lets an answer put text into the chat's message box (the examples in the
 * out-of-scope card). The chat page provides it; elsewhere (tests, a lone card) it is null.
 */
import { createContext, useContext } from 'react'

export const ComposerFillContext = createContext<((text: string) => void) | null>(null)

export const useComposerFill = () => useContext(ComposerFillContext)
