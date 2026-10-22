import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { settings, userOut } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import SettingsPage from './SettingsPage';

afterEach(() => vi.unstubAllGlobals());

const owner = { 'GET /me': { body: session('owner') } };
function page(tab = '') {
  return renderApp(
    <Routes>
      <Route path="/settings" element={<SettingsPage />} />
    </Routes>,
    { route: `/settings${tab}` },
  );
}
const bodies = (calls: { key: string; init?: RequestInit }[], key: string) =>
  calls.filter((c) => c.key === key).map((c) => JSON.parse(String(c.init?.body ?? 'null')) as unknown);

describe('Business tab', () => {
  it('sends one PUT with only the changed field', async () => {
    const user = userEvent.setup();
    const next = settings({ business: { ...settings().business, phone: '111' } });
    const { calls } = stubApi({
      ...owner,
      'GET /settings': { body: settings() },
      'PUT /settings': { body: next },
    });
    page();
    const phone = await screen.findByLabelText('Phone');
    expect(screen.getByRole('button', { name: 'Save business details' })).toBeDisabled();
    await user.clear(phone);
    await user.type(phone, '111');
    await user.click(screen.getByRole('button', { name: 'Save business details' }));
    await waitFor(() => expect(bodies(calls, 'PUT /settings')).toEqual([{ business: { phone: '111' } }]));
    expect(await screen.findByText('Business details saved')).toBeInTheDocument();
  });

  it('shows a message beside a field that is too long and sends nothing', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({ ...owner, 'GET /settings': { body: settings() } });
    page();
    const footer = await screen.findByLabelText('Quotation footer');
    await user.clear(footer);
    await user.click(footer);
    await user.paste('x'.repeat(501));
    await user.click(screen.getByRole('button', { name: 'Save business details' }));
    expect(await screen.findByText('Use at most 500 characters')).toBeInTheDocument();
    expect(bodies(calls, 'PUT /settings')).toEqual([]);
  });
});

describe('Rates & density tab', () => {
  it('explains the assistant rule and sends only the changed number', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner,
      'GET /settings': { body: settings() },
      'PUT /settings': { body: settings({ default_scrap_per_kg: 35 }) },
    });
    page('?tab=rates');
    const scrap = await screen.findByLabelText(/Default scrap rate/);
    expect(
      screen.getByText(/Assistants never see or type the sheet cost or the scrap rate/),
    ).toBeInTheDocument();
    await user.clear(scrap);
    await user.type(scrap, '35');
    await user.click(screen.getByRole('button', { name: 'Save rates & density' }));
    await waitFor(() => expect(bodies(calls, 'PUT /settings')).toEqual([{ default_scrap_per_kg: 35 }]));
  });

  it('warns that unset defaults stop assistant orders, and lets the owner set both in one request', async () => {
    const user = userEvent.setup();
    let saved = settings({ default_sheet_cost_per_kg: null, default_scrap_per_kg: null });
    const { calls } = stubApi({
      ...owner,
      'GET /settings': () => ({ body: saved }),
      'PUT /settings': () => {
        saved = settings();
        return { body: saved };
      },
    });
    page('?tab=rates');
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Default sheet cost is not set');
    expect(alert).toHaveTextContent('Default scrap rate is not set');
    await user.type(screen.getByLabelText(/Default sheet cost/), '70');
    await user.type(screen.getByLabelText(/Default scrap rate/), '33');
    await user.click(screen.getByRole('button', { name: 'Save rates & density' }));
    await waitFor(() =>
      expect(bodies(calls, 'PUT /settings')).toEqual([
        { default_sheet_cost_per_kg: 70, default_scrap_per_kg: 33 },
      ]),
    );
    await waitFor(() => expect(screen.queryByText(/is not set/)).not.toBeInTheDocument());
  });

  it('rejects a zero density and shows the API message when the server refuses', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner,
      'GET /settings': { body: settings() },
      'PUT /settings': { status: 422, body: { detail: 'density must be greater than 0 and at most 100' } },
    });
    page('?tab=rates');
    const density = await screen.findByLabelText(/Steel density/);
    await user.clear(density);
    await user.type(density, '0');
    await user.click(screen.getByRole('button', { name: 'Save rates & density' }));
    expect(await screen.findByText('Density must be more than 0 and at most 100')).toBeInTheDocument();
    expect(bodies(calls, 'PUT /settings')).toEqual([]);
    await user.clear(density);
    await user.type(density, '8');
    await user.click(screen.getByRole('button', { name: 'Save rates & density' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'density must be greater than 0 and at most 100',
    );
  });
});

describe('Reference data tab', () => {
  it('adds a thickness with one POST and refuses a duplicate before asking the API', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner,
      'GET /settings': { body: settings() },
      'POST /settings/thickness': { status: 201, body: { id: 9, mm: 2.5 } },
    });
    page('?tab=reference');
    const input = await screen.findByLabelText('New thickness (mm)');
    await user.type(input, '2');
    await user.click(screen.getByRole('button', { name: 'Add thickness' }));
    expect(await screen.findByText('That thickness is already in the list')).toBeInTheDocument();
    expect(bodies(calls, 'POST /settings/thickness')).toEqual([]);
    await user.clear(input);
    await user.type(input, '2.5');
    await user.click(screen.getByRole('button', { name: 'Add thickness' }));
    await waitFor(() => expect(bodies(calls, 'POST /settings/thickness')).toEqual([{ mm: 2.5 }]));
  });

  it('removes a thickness after confirming', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner,
      'GET /settings': { body: settings() },
      'DELETE /settings/thickness/2': { body: { ok: true } },
    });
    page('?tab=reference');
    await user.click(await screen.findByRole('button', { name: 'Remove 2 mm' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Remove' }));
    await waitFor(() => expect(calls.some((c) => c.key === 'DELETE /settings/thickness/2')).toBe(true));
  });

  it('renames, deactivates and reactivates payment modes with PATCH and never deletes', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner,
      'GET /settings': { body: settings() },
      'PATCH /settings/payment-modes/2': { body: { id: 2, name: 'UPI', active: false } },
      'PATCH /settings/payment-modes/1': { body: { id: 1, name: 'Cash in hand', active: true } },
      'PATCH /settings/payment-modes/3': { body: { id: 3, name: 'Cheque', active: true } },
    });
    page('?tab=reference');
    await user.click(await screen.findByRole('button', { name: 'Deactivate UPI' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Deactivate' }));
    await waitFor(() =>
      expect(bodies(calls, 'PATCH /settings/payment-modes/2')).toEqual([{ active: false }]),
    );

    await user.click(screen.getByRole('button', { name: 'Rename Cash' }));
    const dialog = await screen.findByRole('dialog');
    const name = within(dialog).getByLabelText(/Name/);
    await user.clear(name);
    await user.type(name, 'upi');
    await user.click(within(dialog).getByRole('button', { name: 'Save name' }));
    expect(
      await within(dialog).findByText('A payment mode with that name already exists'),
    ).toBeInTheDocument();
    await user.clear(name);
    await user.type(name, 'Cash in hand');
    await user.click(within(dialog).getByRole('button', { name: 'Save name' }));
    await waitFor(() =>
      expect(bodies(calls, 'PATCH /settings/payment-modes/1')).toEqual([{ name: 'Cash in hand' }]),
    );

    await user.click(screen.getByRole('button', { name: 'Activate Cheque' }));
    await waitFor(() => expect(bodies(calls, 'PATCH /settings/payment-modes/3')).toEqual([{ active: true }]));
    expect(calls.some((c) => c.init?.method === 'DELETE')).toBe(false);
  });

  it('adds a payment mode', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner,
      'GET /settings': { body: settings() },
      'POST /settings/payment-modes': { status: 201, body: { id: 4, name: 'Bank transfer', active: true } },
    });
    page('?tab=reference');
    await user.type(await screen.findByLabelText('New payment mode'), 'Bank transfer');
    await user.click(screen.getByRole('button', { name: 'Add payment mode' }));
    await waitFor(() =>
      expect(bodies(calls, 'POST /settings/payment-modes')).toEqual([{ name: 'Bank transfer' }]),
    );
  });
});

describe('Users tab', () => {
  const users = [
    userOut({ id: 1, username: 'owner-test', role: 'owner' }),
    userOut({ id: 2, username: 'assistant-test' }),
  ];
  const base = { ...owner, 'GET /settings': { body: settings() }, 'GET /users': { body: users } };

  it('lists users with role and status', async () => {
    stubApi(base);
    page('?tab=users');
    const row = (await screen.findByText('assistant-test')).closest('tr')!;
    expect(row).toHaveTextContent('ASSISTANT');
    expect(row).toHaveTextContent('ACTIVE');
    expect(screen.getByText('(you)')).toBeInTheDocument();
  });

  it('shows the API safety-rule message when deactivating yourself is refused', async () => {
    const user = userEvent.setup();
    stubApi({
      ...base,
      'PATCH /users/1': { status: 422, body: { detail: 'you cannot deactivate yourself' } },
    });
    page('?tab=users');
    await user.click(await screen.findByRole('button', { name: 'Deactivate owner-test' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Deactivate' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('you cannot deactivate yourself');
  });

  it('adds an assistant: validates, then one POST with role assistant', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...base,
      'POST /users': { status: 201, body: userOut({ id: 3, username: 'helper-b' }) },
    });
    page('?tab=users');
    await user.type(await screen.findByLabelText(/Username/), 'ab');
    await user.type(screen.getByLabelText(/Temporary password/), 'short');
    await user.click(screen.getByRole('button', { name: 'Add assistant' }));
    expect(await screen.findByText('Username must be 3-64 characters')).toBeInTheDocument();
    expect(screen.getByText('Password must be 8-128 characters')).toBeInTheDocument();
    expect(bodies(calls, 'POST /users')).toEqual([]);
    await user.clear(screen.getByLabelText(/Username/));
    await user.type(screen.getByLabelText(/Username/), 'helper-b');
    await user.clear(screen.getByLabelText(/Temporary password/));
    await user.type(screen.getByLabelText(/Temporary password/), 'a-long-throwaway');
    await user.click(screen.getByRole('button', { name: 'Add assistant' }));
    await waitFor(() =>
      expect(bodies(calls, 'POST /users')).toEqual([
        { username: 'helper-b', password: 'a-long-throwaway', role: 'assistant' },
      ]),
    );
  });

  it('resets a password with one PATCH holding only the password', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({ ...base, 'PATCH /users/2': { body: users[1]! } });
    page('?tab=users');
    await user.click(await screen.findByRole('button', { name: 'Reset password for assistant-test' }));
    const dialog = await screen.findByRole('dialog');
    await user.type(within(dialog).getByLabelText(/New password/), 'short');
    await user.click(within(dialog).getByRole('button', { name: 'Reset password' }));
    expect(await within(dialog).findByText('Use at least 8 characters')).toBeInTheDocument();
    await user.clear(within(dialog).getByLabelText(/New password/));
    await user.type(within(dialog).getByLabelText(/New password/), 'another-throwaway');
    await user.click(within(dialog).getByRole('button', { name: 'Reset password' }));
    await waitFor(() => expect(bodies(calls, 'PATCH /users/2')).toEqual([{ password: 'another-throwaway' }]));
  });
});
