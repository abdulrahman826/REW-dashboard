import { useState, type InputHTMLAttributes } from 'react';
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

/**
 * Text input for numbers. Accepts '1,234.5', hands the parent a decimal STRING (never a float) and '' for
 * empty or invalid text, so amounts reach the API exactly as typed.
 */
export function NumberField({ value, onChange, allowNegative, decimals, className, onBlur, ...rest }: Props) {
  const [text, setText] = useState(value);
  const opts = { allowNegative, decimals };
  const parsed = parseDecimalInput(text, opts);
  if ((parsed ?? '') !== value) setText(value); // the parent changed the value (reset, prefill): follow it
  const invalid = text.trim() !== '' && parsed === null;
  const commaDecimal = invalid && COMMA_DECIMAL.test(text.trim()); // '2,5': never guess, ask for a dot
  return (
    <>
      <input
        {...rest}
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
      {commaDecimal ? (
        <div className="field-error" role="alert">
          Use a dot for decimals
        </div>
      ) : null}
    </>
  );
}
