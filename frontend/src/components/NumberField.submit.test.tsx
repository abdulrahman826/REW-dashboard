import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { NumberField } from './NumberField';

/** An optional amount in a dialog-style form: the Save button sits outside the form, as in our dialogs. */
function OptionalAmount({ onSave, decimals }: { onSave: (value: string) => void; decimals?: number }) {
  const [value, setValue] = useState('');
  return (
    <>
      <form
        id="f"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          onSave(value);
        }}
      >
        <NumberField aria-label="Advance" value={value} onChange={setValue} decimals={decimals} />
      </form>
      <button type="submit" form="f">
        Save
      </button>
    </>
  );
}

describe('a number the field cannot read is never saved as blank', () => {
  it.each([
    ['1000.50', 0, 'Enter a whole number, for example 1000'],
    ['1k', 0, 'Enter a whole number, for example 1000'],
    ['1000/-', 0, 'Enter a whole number, for example 1000'],
    ['Rs 1000', 2, 'Enter the number only, for example 1000.50'],
    ['1.555', 2, 'Use at most 2 decimals'],
    ['5,00', 2, 'Use a dot for decimals'],
  ])('%s (%s decimals): says why, keeps the text and does not save', async (typed, decimals, message) => {
    const onSave = vi.fn();
    render(<OptionalAmount onSave={onSave} decimals={decimals} />);
    const input = screen.getByLabelText('Advance');
    await userEvent.type(input, typed);
    expect(screen.getByText(message)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(onSave).not.toHaveBeenCalled();
    expect(input).toHaveValue(typed);
    expect(input).toHaveFocus();
  });

  it('saves again as soon as the number is corrected', async () => {
    const onSave = vi.fn();
    render(<OptionalAmount onSave={onSave} decimals={0} />);
    const input = screen.getByLabelText('Advance');
    await userEvent.type(input, '1k');
    await userEvent.clear(input);
    await userEvent.type(input, '1,000');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(onSave).toHaveBeenCalledExactlyOnceWith('1000');
  });

  it('still saves a field that is really empty', async () => {
    const onSave = vi.fn();
    render(<OptionalAmount onSave={onSave} />);
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(onSave).toHaveBeenCalledExactlyOnceWith('');
  });
});
