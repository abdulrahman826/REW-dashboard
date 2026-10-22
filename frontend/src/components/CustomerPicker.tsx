import { useId, useState, type KeyboardEvent } from 'react';
import { useCustomerSearch } from '../api/hooks/customers';
import { useDebouncedValue } from '../lib/debounce';
import type { CustomerListItem } from '../api/types';
import { formatRupees } from '../lib/format';
import type { FieldControlProps } from './FormField';

interface Props extends FieldControlProps {
  /** the customer name as typed or picked; a name nobody has yet creates a new customer on save */
  value: string;
  onChange: (name: string) => void;
  disabled?: boolean;
  autoFocus?: boolean;
  onBlur?: () => void;
  /** called with the whole suggestion when one is chosen (after `onChange` with its name) */
  onSelect?: (customer: CustomerListItem) => void;
  /** false where only an existing customer makes sense (filters, merge): no "will be created" hint */
  existingOnly?: boolean;
}

/** Autocomplete over `GET /customers?q=`. Typing a new name is allowed: the order creates that customer. */
export function CustomerPicker({
  value,
  onChange,
  disabled,
  autoFocus,
  onBlur,
  onSelect,
  existingOnly,
  ...field
}: Props) {
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const typed = value.trim();
  const settled = useDebouncedValue(typed, 200);
  const search = useCustomerSearch(settled, open && !disabled);
  const items = search.data?.items ?? [];
  const listed = open && items.length > 0;
  const isNew =
    !existingOnly &&
    typed !== '' &&
    settled === typed &&
    search.isSuccess &&
    !search.isPlaceholderData &&
    !items.some((c) => c.name.toLowerCase() === typed.toLowerCase());

  const pick = (customer: CustomerListItem) => {
    onChange(customer.name);
    onSelect?.(customer);
    setOpen(false);
    setActive(-1);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (items.length === 0) return;
      e.preventDefault();
      setOpen(true);
      const step = e.key === 'ArrowDown' ? 1 : -1;
      setActive((i) => (i + step + items.length) % items.length);
    } else if (e.key === 'Enter' && listed && active >= 0 && items[active]) {
      e.preventDefault(); // choose the suggestion; without a highlighted one Enter submits the form as usual
      pick(items[active]);
    } else if (e.key === 'Escape' && open) {
      e.stopPropagation();
      setOpen(false);
    }
  };

  return (
    <div className="picker">
      <input
        {...field}
        className="control"
        type="text"
        role="combobox"
        aria-expanded={listed}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={listed && active >= 0 ? `${listId}-${active}` : undefined}
        autoComplete="off"
        maxLength={120}
        autoFocus={autoFocus}
        disabled={disabled}
        value={value}
        onChange={(e) => {
          onChange(e.target.value);
          setOpen(true);
          setActive(-1);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => {
          setOpen(false);
          onBlur?.();
        }}
        onKeyDown={onKeyDown}
      />
      <ul id={listId} role="listbox" aria-label="Matching customers" className="picker-list" hidden={!listed}>
        {items.map((c, i) => (
          <li
            key={c.id}
            id={`${listId}-${i}`}
            role="option"
            aria-selected={i === active}
            className={i === active ? 'picker-option active' : 'picker-option'}
            onMouseDown={(e) => {
              e.preventDefault(); // keep focus in the input
              pick(c);
            }}
          >
            <span>{c.name}</span>
            <span className="muted picker-meta">
              {[c.place, c.outstanding_paise > 0 ? `owes ${formatRupees(c.outstanding_paise, 'paise')}` : '']
                .filter(Boolean)
                .join(' · ')}
            </span>
          </li>
        ))}
      </ul>
      {isNew ? (
        <div className="hint" role="status">
          New customer - "{typed}" will be created when you save.
        </div>
      ) : null}
    </div>
  );
}
