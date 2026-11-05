/**
 * Task 4.13: example questions, one for each kind the system answers
 * (language/service.py OUT_OF_SCOPE_MESSAGE).
 */
export const EXAMPLES = [
  { kind: 'Assess', text: 'My login page has no rate limiting and accepts unsanitised input.' },
  { kind: 'Verify', text: 'Is my app open to A03? Inputs are not sanitised.' },
  { kind: 'Describe', text: 'What is the severity of broken access control?' },
] as const
