import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Table, type Column } from './Table';

interface Row {
  id: number;
  name: string;
  amount: string;
}
const columns: Column<Row>[] = [
  { key: 'name', header: 'Name', render: (r) => r.name, sortKey: 'name' },
  { key: 'amount', header: 'Amount', render: (r) => r.amount, numeric: true },
];
const rows: Row[] = [
  { id: 1, name: 'Test Customer A', amount: '₹100' },
  { id: 2, name: 'Test Customer B', amount: '₹2,000' },
];

describe('Table', () => {
  it('renders headers and rows with numeric cells right-aligned', () => {
    render(<Table columns={columns} rows={rows} rowKey={(r) => r.id} caption="Customers" />);
    expect(screen.getByRole('table', { name: 'Customers' })).toBeInTheDocument();
    expect(screen.getAllByRole('row')).toHaveLength(3);
    expect(screen.getByRole('columnheader', { name: 'Amount' })).toHaveClass('num');
    expect(screen.getByText('₹2,000').closest('td')).toHaveClass('num');
  });

  it('shows skeleton rows while loading and the empty message when there are no rows', () => {
    const { rerender } = render(<Table columns={columns} rows={[]} rowKey={(r) => r.id} loading />);
    expect(screen.getByRole('table')).toHaveAttribute('aria-busy', 'true');
    rerender(<Table columns={columns} rows={[]} rowKey={(r) => r.id} emptyMessage="Nothing here" />);
    expect(screen.getByText('Nothing here')).toBeInTheDocument();
  });

  it('calls onRowClick for a click and for Enter on a focused row', async () => {
    const onRowClick = vi.fn();
    render(<Table columns={columns} rows={rows} rowKey={(r) => r.id} onRowClick={onRowClick} />);
    await userEvent.click(screen.getByText('Test Customer A'));
    expect(onRowClick).toHaveBeenCalledWith(rows[0]);
    const row = screen.getByText('Test Customer B').closest('tr')!;
    row.focus();
    await userEvent.keyboard('{Enter}');
    expect(onRowClick).toHaveBeenLastCalledWith(rows[1]);
  });

  it('sorts through onSort and exposes aria-sort', async () => {
    const onSort = vi.fn();
    render(
      <Table
        columns={columns}
        rows={rows}
        rowKey={(r) => r.id}
        sort={{ key: 'name', dir: 'asc' }}
        onSort={onSort}
      />,
    );
    const header = screen.getByRole('columnheader', { name: /Name/ });
    expect(header).toHaveAttribute('aria-sort', 'ascending');
    await userEvent.click(within(header).getByRole('button'));
    expect(onSort).toHaveBeenCalledWith({ key: 'name', dir: 'desc' });
    expect(screen.getByRole('columnheader', { name: 'Amount' })).not.toHaveAttribute('aria-sort');
  });
});
