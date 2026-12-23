import { useEffect, useRef, useState, type InputHTMLAttributes } from 'react';
import { parseDecimalInput } from '../lib/format';

interface Props extends Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange' | 'type'> {
  /** canonical decimal string ('1234.5') or '' when empty/invalid */
  value: string;
  onChange: (value: string) => void;
  allowNegative?: boolean;
  /** max decimal places; 0 = whole numbers only */
  decimals?: number;
}

/** exactly one comma followed by one or two digits, e.g. '2,5' or '12,50' */
const COMMA_DECIMAL = /^[^,.]*\d,\d{1,2}$/;

function whyUnreadable(text: string, allowNegative?: boolean, decimals?: number): string {
  const s = text.trim();
  if (COMMA_DECIMAL.test(s)) return 'Use a dot for decimals'; // '2,5': never guess, ask for a dot
  if (!allowNegative && /^-[\d.,]+$/.test(s)) return 'A minus sign is not allowed here';
  if (decimals === 0) return 'Enter a whole number, for example 1000';
  if (decimals !== undefined && parseDecimalInput(s, { allowNegative }) !== null)
    return `Use at most ${decimals} decimals`;
  return 'Enter the number only, for example 1000.50';
}

/** For a save button that does not submit a form: moves to the first number that cannot be read, if there is one. */
export function focusUnreadableNumber(root: HTMLElement | null): boolean {
  const input = root?.querySelector<HTMLElement>('input[data-unreadable]');
  input?.focus();
  return Boolean(input);
}

/**
 * Text input for numbers. Accepts '1,234.5', hands the parent a decimal STRING (never a float) and '' for
 * empty or invalid text, so amounts reach the API exactly as typed. The parent cannot tell those two apart, so
 * while the text is invalid the field says why and holds back the form it belongs to: '1k' is never saved as blank.
 */
export function NumberField({ value, onChange, allowNegative, decimals, className, onBlur, ...rest }: Props) {
  const [text, setText] = useState(value);
  const opts = { allowNegative, decimals };
  const parsed = parseDecimalInput(text, opts);
  if ((parsed ?? '') !== value) setText(value); // the parent changed the value (reset, prefill): follow it
  const invalid = text.trim() !== '' && parsed === null;
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const form = input.current?.form;
    if (!invalid || !form) return;
    const hold = (e: Event) => {
      e.preventDefault();
      e.stopImmediatePropagation(); // before React's own handler, which listens further up
      focusUnreadableNumber(form);
    };
    form.addEventListener('submit', hold);
    return () => form.removeEventListener('submit', hold);
  }, [invalid]);
  return (
    <>
      <input
        {...rest}
        ref={input}
        data-unreadable={invalid ? '' : undefined}
        type="text"
        inputMode={decimals === 0 ? 'numeric' : 'decimal'}
        autoComplete="off"
        className={`control num${className ? ` ${className}` : ''}`}
        aria-invalid={invalid ? true : rest['aria-invalid']}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          onChange(parseDecimalInput(e.target.value, opts) ?? '');
        }}
        onBlur={(e) => {
          if (parsed !== null) setText(parsed);
          onBlur?.(e);
        }}
      />
      {invalid ? (
        <div className="field-error" role="alert">
          {whyUnreadable(text, allowNegative, decimals)}
        </div>
      ) : null}
    </>
  );
}
