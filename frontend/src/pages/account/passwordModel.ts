export const MIN_PASSWORD = 8;
export const MAX_PASSWORD = 128;

/** Checks a new password like the API does (8-128 characters). */
export function passwordProblem(password: string): string | undefined {
  if (password.length < MIN_PASSWORD) return `Use at least ${MIN_PASSWORD} characters`;
  if (password.length > MAX_PASSWORD) return `Use at most ${MAX_PASSWORD} characters`;
  return undefined;
}

/** A hint, not a rule: the API only demands the length. */
export function passwordStrength(password: string): { label: string; tone: 'warn' | 'ok' | 'neutral' } {
  if (password === '') return { label: '', tone: 'neutral' };
  if (password.length < MIN_PASSWORD) return { label: 'Too short', tone: 'warn' };
  const kinds = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(password)).length;
  if (password.length >= 12 && kinds >= 2) return { label: 'Strong', tone: 'ok' };
  return { label: 'Acceptable - a longer one, mixing letters and digits, is stronger', tone: 'neutral' };
}

export interface PasswordForm {
  current: string;
  next: string;
  confirm: string;
}
export type PasswordField = keyof PasswordForm;

export function validatePasswordForm(f: PasswordForm): Partial<Record<PasswordField, string>> {
  const errors: Partial<Record<PasswordField, string>> = {};
  if (f.current === '') errors.current = 'Enter your current password';
  const problem = passwordProblem(f.next);
  if (problem) errors.next = problem;
  else if (f.next === f.current) errors.next = 'Choose a password different from the current one';
  if (f.confirm !== f.next) errors.confirm = 'The two new passwords do not match';
  return errors;
}
