import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { NumberField } from './NumberField';

function Harness({ initial = '', decimals }: { initial?: string; decimals?: number }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <NumberField aria-label="Weight" value={value} onChange={setValue} decimals={decimals} />
      <output data-testid="value">[{value}]</output>
    </>
  );
}

describe('NumberField', () => {
  it('turns typed text such as 1,234.5 into a decimal string', async () => {
    render(<Harness />);
    await userEvent.type(screen.getByLabelText('Weight'), '1,234.5');
    expect(screen.getByTestId('value')).toHaveTextContent('[1234.5]');
  });

  it('reports junk as an empty value and marks the field invalid', async () => {
    render(<Harness initial="5" />);
    const input = screen.getByLabelText('Weight');
    await userEvent.clear(input);
    await userEvent.type(input, '12abc');
    expect(screen.getByTestId('value')).toHaveTextContent('[]');
    expect(input).toHaveAttribute('aria-invalid', 'true');
  });

  it('does not mark an empty field invalid', () => {
    render(<Harness />);
    expect(screen.getByLabelText('Weight')).not.toHaveAttribute('aria-invalid');
  });

  it('rejects too many decimals', async () => {
    render(<Harness decimals={0} />);
    await userEvent.type(screen.getByLabelText('Weight'), '2.5');
    expect(screen.getByTestId('value')).toHaveTextContent('[]');
  });

  it('tidies grouped text on blur', async () => {
    render(<Harness />);
    const input = screen.getByLabelText('Weight');
    await userEvent.type(input, '1,000.50');
    expect(input).toHaveValue('1,000.50');
    await userEvent.tab();
    expect(input).toHaveValue('1000.50');
  });

  it('shows the value it is given', () => {
    render(<Harness initial="42.125" />);
    expect(screen.getByLabelText('Weight')).toHaveValue('42.125');
  });
});

describe('NumberField comma decimals', () => {
  it.each(['2,5', '12,50'])(
    'warns "Use a dot for decimals" for %s and treats it as invalid',
    async (typed) => {
      render(<Harness />);
      const input = screen.getByLabelText('Weight');
      await userEvent.type(input, typed);
      expect(screen.getByText('Use a dot for decimals')).toBeInTheDocument();
      expect(screen.getByTestId('value')).toHaveTextContent('[]');
      expect(input).toHaveAttribute('aria-invalid', 'true');
    },
  );

  it.each(['1,234', '2.5', '1,23,456', '2,5x'])('does not show the warning for %s', async (typed) => {
    render(<Harness />);
    await userEvent.type(screen.getByLabelText('Weight'), typed);
    expect(screen.queryByText('Use a dot for decimals')).not.toBeInTheDocument();
  });

  it('removes the warning once the text is fixed', async () => {
    render(<Harness />);
    const input = screen.getByLabelText('Weight');
    await userEvent.type(input, '2,5');
    await userEvent.clear(input);
    await userEvent.type(input, '2.5');
    expect(screen.queryByText('Use a dot for decimals')).not.toBeInTheDocument();
    expect(screen.getByTestId('value')).toHaveTextContent('[2.5]');
  });
});
