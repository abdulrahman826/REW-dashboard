import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import type { ReportDaily } from '../../api/types';
import { job, reportSummary } from '../../test/fixtures';
import { DailyLists } from './ReportParts';

it('orders of the day show where they really stand, as the order list does', () => {
  const daily = {
    date: '2026-10-22',
    summary: reportSummary(),
    orders: [
      job({ id: 1, lifecycle: 'cancelled', status: 'OPEN' }),
      job({ id: 2, lifecycle: 'pending', status: 'OPEN' }),
      job({ id: 3, lifecycle: 'in_progress', status: 'OPEN' }),
    ],
    payments: [],
    scrap_sales: [],
  } as unknown as ReportDaily;
  render(
    <MemoryRouter>
      <DailyLists daily={daily} />
    </MemoryRouter>,
  );
  for (const text of ['CANCELLED', 'PENDING', 'IN PROGRESS'])
    expect(screen.getByText(text)).toBeInTheDocument();
  expect(screen.queryByText('OPEN')).not.toBeInTheDocument();
});
