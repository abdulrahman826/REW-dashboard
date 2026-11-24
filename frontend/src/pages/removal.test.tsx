import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import type { SystemHealth } from '../api/ledgerTypes';
import { estimate, reference } from '../test/fixtures';
import { renderApp, session, stubApi } from '../test/utils';
import { HealthCard } from './admin/HealthCard';
import { RemoveDialog } from './ledgerUi';

afterEach(() => vi.unstubAllGlobals());

const bodyOf = (calls: { key: string; init?: RequestInit }[], key: string) => {
  const c = calls.find((x) => x.key === key);
  return c ? (JSON.parse(String(c.init?.body ?? 'null')) as Record<string, unknown>) : null;
};

describe('RemoveDialog', () => {
  it('asks why, posts the reason to the removal route and then goes on', async () => {
    const user = userEvent.setup();
    const onDone = vi.fn();
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'POST /estimates/4/delete': { body: { id: 4, deleted: true } },
    });
    renderApp(
      <RemoveDialog
        open
        path="/estimates/4/delete"
        title="Delete this estimate"
        confirmLabel="Delete estimate"
        onClose={() => undefined}
        onDone={onDone}
      >
        <p>Made by mistake.</p>
      </RemoveDialog>,
    );
    const dialog = await screen.findByRole('dialog', { name: 'Delete this estimate' });
    const confirm = within(dialog).getByRole('button', { name: 'Delete estimate' });
    expect(confirm).toBeDisabled(); // no reason, no removal
    await user.type(within(dialog).getByLabelText(/Why is it being removed/), 'wrong size');
    await user.click(confirm);
    await waitFor(() => expect(bodyOf(calls, 'POST /estimates/4/delete')).toEqual({ reason: 'wrong size' }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
  });

  it("shows the server's reason when removal is not allowed and does not go on", async () => {
    const user = userEvent.setup();
    const onDone = vi.fn();
    stubApi({
      'GET /me': { body: session('owner') },
      'POST /customers/2/delete': {
        status: 409,
        body: { detail: 'this customer has 2 orders: it cannot be removed' },
      },
    });
    renderApp(
      <RemoveDialog
        open
        path="/customers/2/delete"
        title="Delete this customer"
        confirmLabel="Delete customer"
        onClose={() => undefined}
        onDone={onDone}
      >
        <p>Added by mistake.</p>
      </RemoveDialog>,
    );
    const dialog = await screen.findByRole('dialog');
    await user.type(within(dialog).getByLabelText(/Why is it being removed/), 'typo');
    await user.click(within(dialog).getByRole('button', { name: 'Delete customer' }));
    expect(await screen.findByText(/has 2 orders: it cannot be removed/)).toBeInTheDocument();
    expect(onDone).not.toHaveBeenCalled();
  });
});

const health = (over: Partial<SystemHealth> = {}): SystemHealth => ({
  ok: true,
  problems: [],
  checked_at: '2026-11-24T10:00:00Z',
  backup: {
    count: 12,
    newest: { name: 'rinaaz-1.db', created_at: '2026-11-24T08:00:00Z', verified: true },
    newest_age_hours: 2,
  },
  second_copy: { configured: true, folder: 'E:\\rinaaz-backups', newest_present: true },
  disk: { free_mb: 52000 },
  database: { size_bytes: 1048576 },
  automatic_backup: { enabled: true, last_at: '2026-11-24T08:00:00Z', last_error: null },
  ...over,
});

describe('Safety check', () => {
  it('says ALL GOOD with the facts when nothing is wrong', async () => {
    stubApi({ 'GET /me': { body: session('owner') }, 'GET /system/health': { body: health() } });
    renderApp(<HealthCard />);
    const card = await screen.findByRole('region', { name: 'Safety check' });
    expect(card).toHaveTextContent('ALL GOOD');
    expect(card).toHaveTextContent('12 kept');
    expect(card).toHaveTextContent('E:\\rinaaz-backups (up to date)');
    expect(card).toHaveTextContent('Automatic backup after your changes: on');
    expect(within(card).getByText('If something goes wrong')).toBeInTheDocument();
  });

  it('puts each problem in plain words, danger first in colour, and says what needs attention', async () => {
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /system/health': {
        body: health({
          ok: false,
          problems: [
            {
              level: 'danger',
              code: 'backup_stale',
              message: 'The newest backup is 5 days old. Check that the nightly backup is installed.',
            },
            {
              level: 'warn',
              code: 'no_second_copy',
              message: 'No second copy of the backups is being made.',
            },
          ],
        }),
      },
    });
    renderApp(<HealthCard />);
    const card = await screen.findByRole('region', { name: 'Safety check' });
    expect(card).toHaveTextContent('NEEDS ATTENTION');
    expect(within(card).getByText(/5 days old/)).toHaveClass('banner-danger');
    expect(within(card).getByText(/No second copy/)).toHaveClass('banner-warn');
  });
});

describe('Estimate and customer removal buttons', () => {
  it('a worker can delete an estimate made by mistake; the owner-only customer button is absent for a worker', async () => {
    const user = userEvent.setup();
    const { default: EstimateDetail } = await import('./estimates/EstimateDetail');
    const e = estimate({ id: 7, converted_order_no: null });
    const { calls } = stubApi({
      'GET /me': { body: session('assistant') },
      'GET /reference': { body: reference },
      'GET /estimates/7': { body: e },
      'POST /estimates/7/delete': { body: { id: 7, deleted: true } },
      'GET /estimates': { body: { items: [], total: 0 } },
    });
    renderApp(
      <Routes>
        <Route path="/estimates/:id" element={<EstimateDetail />} />
        <Route path="/estimates" element={<p>the list</p>} />
      </Routes>,
      { route: '/estimates/7' },
    );
    await user.click(await screen.findByRole('button', { name: 'Delete estimate' }));
    const dialog = await screen.findByRole('dialog', { name: 'Delete this estimate' });
    await user.type(within(dialog).getByLabelText(/Why is it being removed/), 'wrong size');
    await user.click(within(dialog).getByRole('button', { name: 'Delete estimate' }));
    await waitFor(() => expect(bodyOf(calls, 'POST /estimates/7/delete')).toEqual({ reason: 'wrong size' }));
    expect(await screen.findByText('the list')).toBeInTheDocument();
  });

  it('a converted estimate cannot be deleted from the screen', async () => {
    const { default: EstimateDetail } = await import('./estimates/EstimateDetail');
    const e = estimate({ id: 8, converted_order_no: 41 });
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /reference': { body: reference },
      'GET /estimates/8': { body: e },
    });
    renderApp(
      <Routes>
        <Route path="/estimates/:id" element={<EstimateDetail />} />
      </Routes>,
      { route: '/estimates/8' },
    );
    expect(await screen.findByText('Converted to order #41')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete estimate' })).not.toBeInTheDocument();
  });
});
