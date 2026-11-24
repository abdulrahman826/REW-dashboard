import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import type { WorkerDetail, WorkerOut } from '../../api/ledgerTypes';
import { renderApp, session, stubApi } from '../../test/utils';
import WorkerDetailPage from './WorkerDetail';
import WorkersList from './WorkersList';

afterEach(() => vi.unstubAllGlobals());

const bodyOf = (calls: { key: string; init?: RequestInit }[], key: string) => {
  const c = calls.find((x) => x.key === key);
  return c ? (JSON.parse(String(c.init?.body ?? 'null')) as Record<string, unknown>) : null;
};
const worker = (over: Partial<WorkerDetail> = {}): WorkerDetail => ({
  id: 3,
  name: 'Test Worker Left',
  phone: null,
  joined_on: '2026-01-01',
  left_on: null,
  active: true,
  monthly_paise: 1500000,
  advance_outstanding_paise: 300000,
  salary_outstanding_paise: 0,
  salary_history: [{ effective_from: '2026-01-01', monthly_paise: 1500000, set_at: null }],
  periods: [],
  advances: [],
  ...over,
});
function page(w: WorkerDetail) {
  const api = stubApi({
    'GET /me': { body: session('owner') },
    'GET /workers/3': { body: w },
    'PATCH /workers/3': { body: { ...w, active: false } },
  });
  renderApp(
    <Routes>
      <Route path="/workers/:id" element={<WorkerDetailPage />} />
    </Routes>,
    { route: '/workers/3' },
  );
  return api;
}

describe('A worker who left the shop', () => {
  it('the owner marks them as left with the last working day, and is warned about the advance', async () => {
    const user = userEvent.setup();
    const { calls } = page(worker());
    await user.click(await screen.findByRole('button', { name: 'Worker left the shop' }));
    const dialog = await screen.findByRole('dialog', { name: /Test Worker Left left the shop/ });
    expect(dialog).toHaveTextContent('still owes');
    expect(dialog).toHaveTextContent('₹3,000');
    expect(dialog).toHaveTextContent('stay in the records');
    await user.click(within(dialog).getByRole('button', { name: 'Mark as left' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'PATCH /workers/3')).toMatchObject({ active: false, left_on: expect.stringMatching(/^\d{4}-\d\d-\d\d$/) }),
    );
  });

  it('a worker who left shows "Worker is back" instead, which makes them current again', async () => {
    const user = userEvent.setup();
    const { calls } = page(worker({ active: false, left_on: '2026-10-31' }));
    expect(await screen.findByText(/left 31 Oct 2026|left 31-Oct-2026/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Worker left the shop' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Worker is back' }));
    await waitFor(() => expect(bodyOf(calls, 'PATCH /workers/3')).toEqual({ left_on: null, active: true }));
  });

  it('the list hides workers who left until "Show workers who left" is ticked', async () => {
    const user = userEvent.setup();
    const current: WorkerOut = { ...worker(), id: 1, name: 'Test Worker Stays' };
    const gone: WorkerOut = { ...worker(), id: 2, name: 'Test Worker Gone', active: false, left_on: '2026-10-31' };
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /workers': { body: { items: [current], total: 1 } },
    });
    renderApp(<WorkersList />);
    expect(await screen.findByRole('link', { name: 'Test Worker Stays' })).toBeInTheDocument();
    expect(calls.find((c) => c.key === 'GET /workers')?.url ?? '').not.toContain('include_inactive=true');
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /workers': { body: { items: [current, gone], total: 2 } },
    });
    await user.click(screen.getByLabelText('Show workers who left'));
    expect(await screen.findByRole('link', { name: 'Test Worker Gone (left)' })).toBeInTheDocument();
  });
});
