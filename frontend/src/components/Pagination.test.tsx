import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Pagination } from './Pagination';

describe('Pagination', () => {
  it('shows the range and moves by one page', async () => {
    const onChange = vi.fn();
    render(<Pagination total={120} limit={50} offset={50} onChange={onChange} />);
    expect(screen.getByText('51-100 of 120')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(onChange).toHaveBeenLastCalledWith(100);
    await userEvent.click(screen.getByRole('button', { name: 'Previous' }));
    expect(onChange).toHaveBeenLastCalledWith(0);
  });

  it('disables the ends and handles an empty list', () => {
    const { rerender } = render(<Pagination total={30} limit={50} offset={0} onChange={() => undefined} />);
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();
    rerender(<Pagination total={0} limit={50} offset={0} onChange={() => undefined} />);
    expect(screen.getByText('0-0 of 0')).toBeInTheDocument();
  });

  it('reports a new page size', async () => {
    const onLimitChange = vi.fn();
    render(
      <Pagination
        total={500}
        limit={25}
        offset={0}
        onChange={() => undefined}
        onLimitChange={onLimitChange}
      />,
    );
    await userEvent.selectOptions(screen.getByLabelText('Rows'), '100');
    expect(onLimitChange).toHaveBeenCalledWith(100);
  });
});
