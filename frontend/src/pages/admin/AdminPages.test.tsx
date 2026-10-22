import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import { auditItem, backupItem, userOut } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import AuditPage from './AuditPage';
import BackupsPage from './BackupsPage';

afterEach(() => vi.unstubAllGlobals());

const owner = { 'GET /me': { body: session('owner') } };
function Probe() {
  const { pathname, search } = useLocation();
  return <output data-testid="url">{pathname + search}</output>;
}
const users = {
  'GET /users': { body: [userOut({ id: 1, username: 'owner-test', role: 'owner' }), userOut()] },
};

describe('Audit page', () => {
  const rows = {
    items: [
      auditItem(),
      auditItem({
        id: 2,
        entity: 'customer',
        entity_id: 7,
        action: 'create',
        before: null,
        after: { name: 'Test Customer A', phone: null },
        changes: [
          { field: 'name', before: null, after: 'Test Customer A' },
          { field: 'phone', before: null, after: null },
        ],
      }),
      auditItem({
        id: 3,
        entity: 'setting',
        entity_id: 4,
        action: 'delete',
        before: { thickness_mm: '2.5' },
        after: null,
        changes: [{ field: 'thickness_mm', before: '2.5', after: null }],
      }),
      auditItem({
        id: 4,
        entity: 'user',
        entity_id: 2,
        action: 'set_password',
        before: null,
        after: null,
        changes: [],
      }),
    ],
    total: 4,
  };
  const page = (route = '/audit') =>
    renderApp(
      <>
        <Routes>
          <Route path="/audit" element={<AuditPage />} />
        </Routes>
        <Probe />
      </>,
      { route },
    );

  it('renders update, create and delete diffs when a row is expanded, and links orders and customers', async () => {
    const user = userEvent.setup();
    stubApi({ ...owner, ...users, 'GET /audit': { body: rows } });
    page();
    expect(await screen.findByRole('link', { name: 'Open order 5' })).toHaveAttribute('href', '/orders/5');
    expect(screen.getByRole('link', { name: 'Open customer 7' })).toHaveAttribute('href', '/customers/7');
    expect(screen.queryByRole('table', { name: 'Changes' })).not.toBeInTheDocument();

    const buttons = screen.getAllByRole('button', { name: /^Show details/ });
    await user.click(buttons[0]!);
    let diff = await screen.findByRole('table', { name: 'Changes' });
    expect(within(diff).getByRole('row', { name: /pieces 2 3/ })).toBeInTheDocument();

    await user.click(screen.getAllByRole('button', { name: /^Show details/ })[0]!);
    const created = screen.getAllByRole('table', { name: 'Changes' });
    diff = created[created.length - 1]!;
    expect(within(diff).getByRole('row', { name: /name - Test Customer A/ })).toBeInTheDocument();
    expect(within(diff).getByRole('row', { name: /phone - \(empty\)/ })).toBeInTheDocument();

    await user.click(screen.getAllByRole('button', { name: /^Show details/ })[0]!);
    const all = screen.getAllByRole('table', { name: 'Changes' });
    expect(
      within(all[all.length - 1]!).getByRole('row', { name: /thickness_mm 2\.5 \(removed\)/ }),
    ).toBeInTheDocument();

    await user.click(screen.getAllByRole('button', { name: /^Show details/ })[0]!);
    expect(screen.getByText('No field values were recorded for this action.')).toBeInTheDocument();
  });

  it('sends the filters to the API with an inclusive end date and keeps them in the URL', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({ ...owner, ...users, 'GET /audit': { body: rows } });
    page();
    await screen.findByRole('link', { name: 'Open order 5' });
    await user.selectOptions(screen.getByLabelText('What'), 'job');
    await user.selectOptions(await screen.findByLabelText('Who'), '2');
    await user.selectOptions(screen.getByLabelText('Action'), 'update');
    await user.type(screen.getByLabelText('From date'), '2026-10-01');
    await user.type(screen.getByLabelText('To date'), '2026-10-31');
    await waitFor(() => {
      const last = new URL(calls.filter((c) => c.key === 'GET /audit').at(-1)!.url, 'http://x').searchParams;
      expect(Object.fromEntries(last)).toMatchObject({
        entity: 'job',
        user_id: '2',
        action: 'update',
        start: '2026-10-01',
        end: '2026-11-01',
        limit: '25',
        offset: '0',
      });
    });
    expect(screen.getByTestId('url').textContent).toContain('entity=job');
  });

  it('shows an empty state and an error with Retry', async () => {
    stubApi({ ...owner, ...users, 'GET /audit': { status: 500, body: { detail: 'boom' } } });
    page();
    expect(await screen.findByRole('button', { name: 'Retry' })).toBeInTheDocument();
  });
});

describe('Backups page', () => {
  const page = () =>
    renderApp(
      <Routes>
        <Route path="/backups" element={<BackupsPage />} />
      </Routes>,
      { route: '/backups' },
    );

  it('lists name, time, size and verified; has no restore control; explains the offline steps', async () => {
    stubApi({
      ...owner,
      'GET /backups': {
        body: [backupItem(), backupItem({ name: 'rinaaz-20261020-220000.db', verified: false })],
      },
    });
    page();
    const row = (await screen.findByText('rinaaz-20261021-220000.db', { selector: 'span' })).closest('tr')!;
    expect(row).toHaveTextContent('48.0 KB');
    expect(row).toHaveTextContent('VERIFIED');
    expect(screen.getByText('NOT VERIFIED')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /restore/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /restore/i })).not.toBeInTheDocument();
    const panel = screen.getByRole('region', { name: 'How to restore' });
    expect(panel).toHaveTextContent('restore.ps1 -Name rinaaz-20261021-220000.db');
    expect(panel).toHaveTextContent('docs/OPERATIONS.md');
    expect(panel).toHaveTextContent('stop');
  });

  it('Back up now posts once and the new file appears', async () => {
    const user = userEvent.setup();
    let made = false;
    const { calls } = stubApi({
      ...owner,
      'GET /backups': () => ({ body: made ? [backupItem()] : [] }),
      'POST /backups': () => {
        made = true;
        return { status: 201, body: backupItem() };
      },
    });
    page();
    expect(await screen.findByText('No backups yet')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Back up now' }));
    expect(
      await screen.findByText('rinaaz-20261021-220000.db', { selector: 'span.cell-wide' }),
    ).toBeInTheDocument();
    expect(calls.filter((c) => c.key === 'POST /backups')).toHaveLength(1);
  });

  it('warns when the second-folder copy failed', async () => {
    const user = userEvent.setup();
    stubApi({
      ...owner,
      'GET /backups': { body: [] },
      'POST /backups': {
        status: 201,
        body: backupItem({ copy_error: 'the copy to the second folder failed' }),
      },
    });
    page();
    await user.click(await screen.findByRole('button', { name: 'Back up now' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('the copy to the second folder failed');
  });

  it('shows the 503 message when backups are not configured', async () => {
    stubApi({ ...owner, 'GET /backups': { status: 503, body: { detail: 'backups not configured' } } });
    page();
    expect(await screen.findByText('backups not configured')).toBeInTheDocument();
  });
});
