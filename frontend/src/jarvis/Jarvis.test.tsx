import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../routes';
import { customerDetail, customerItem, job, reference } from '../test/fixtures';
import { renderApp, session, stubApi, type Reply } from '../test/utils';

afterEach(() => vi.unstubAllGlobals());

const ahmed = customerItem({ id: 1, name: 'Ahmed', place: 'Old Town', phone: '111' });
const ahmedKhan = customerItem({ id: 2, name: 'Ahmed Khan', place: 'Bus Stand', phone: null });

const base = (role: 'owner' | 'assistant' = 'owner') => ({
  'GET /me': { body: session(role) },
  'GET /reference': { body: reference },
  'GET /jobs': { body: { items: [job()], total: 1 } },
  'GET /customers': { body: { items: [ahmed, ahmedKhan], total: 2 } },
  'GET /customers/2': {
    body: customerDetail({
      id: 2,
      name: 'Ahmed Khan',
      place: 'Bus Stand',
      phone: null,
      outstanding_paise: 150_000,
    }),
  },
});

async function open(routes: Record<string, Reply | (() => Reply)> = base()) {
  const stub = stubApi(routes);
  renderApp(<AppRoutes />, { route: '/orders' });
  await screen.findByRole('heading', { level: 1, name: 'Orders' });
  await userEvent.click(screen.getByRole('button', { name: 'JARVIS' }));
  return { ...stub, panel: screen.getByRole('complementary', { name: 'JARVIS' }) };
}
const say = async (text: string) =>
  userEvent.type(screen.getByRole('textbox', { name: 'Ask JARVIS' }), `${text}{Enter}`);

describe('the JARVIS panel', () => {
  it('opens from the header with the text box focused, and closes back to the button', async () => {
    const { panel } = await open();
    expect(screen.getByRole('textbox', { name: 'Ask JARVIS' })).toHaveFocus();
    expect(panel).toHaveTextContent('Nothing is saved until you confirm it.');
    await userEvent.click(within(panel).getByRole('button', { name: 'Close JARVIS' }));
    expect(screen.queryByRole('complementary', { name: 'JARVIS' })).toBeNull();
    expect(screen.getByRole('button', { name: 'JARVIS' })).toHaveFocus();

    await userEvent.click(screen.getByRole('button', { name: 'JARVIS' }));
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('complementary', { name: 'JARVIS' })).toBeNull();
  });

  it('shows the question, asks which customer, answers the chosen one, using reads only', async () => {
    const { panel, calls } = await open();
    await say('Ahmed ka balance');
    expect(await within(panel).findByText('2 customers could be "ahmed". Which one?')).toBeInTheDocument();
    expect(panel).toHaveTextContent('Ahmed ka balance');
    expect(panel).not.toHaveTextContent('₹');

    await userEvent.click(within(panel).getByRole('button', { name: 'Ahmed Khan · Bus Stand' }));
    expect(await within(panel).findByText('Ahmed Khan (Bus Stand) owes ₹1,500.')).toBeInTheDocument();
    expect(calls.every((c) => (c.init?.method ?? 'GET') === 'GET')).toBe(true);
  });

  it('keeps the conversation when a reply link moves to another page', async () => {
    const { panel } = await open({ ...base(), 'GET /jobs/5': { body: { ...job(), payments: [] } } });
    await say('show order 12');
    await userEvent.click(await within(panel).findByRole('link', { name: 'Open order' }));
    expect(await screen.findByRole('heading', { level: 1, name: /Order #12/ })).toBeInTheDocument();
    expect(screen.getByRole('complementary', { name: 'JARVIS' })).toHaveTextContent('show order 12');
  });

  it('shows that it is working and does not take a second question meanwhile', async () => {
    let release: () => void = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    const { panel, fn } = await open();
    const real = fn.getMockImplementation()!;
    fn.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.startsWith('/api/jobs?start')) await held;
      return real(url, init);
    });
    await userEvent.click(within(panel).getByRole('button', { name: 'Today’s orders' }));
    expect(within(panel).getByRole('status')).toHaveTextContent('Looking it up');
    expect(within(panel).getByRole('button', { name: 'Send' })).toBeDisabled();
    release();
    expect(await within(panel).findByText('1 order is dated today.')).toBeInTheDocument();
    expect(within(panel).queryByRole('status')).toBeNull();
  });

  it('shows a server failure as an error', async () => {
    const { panel } = await open({
      ...base(),
      'GET /customers': { status: 500, body: { detail: 'internal error' } },
    });
    await say('Ahmed balance');
    const line = await within(panel).findByText('Could not look that up: internal error');
    expect(line.closest('li')).toHaveClass('jarvis-error');
  });

  it('goes to the login page when the session is no longer accepted', async () => {
    await open({ ...base(), 'GET /customers': { status: 401, body: { detail: 'login required' } } });
    await say('Ahmed balance');
    expect(await screen.findByRole('button', { name: 'Log in' })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole('complementary', { name: 'JARVIS' })).toBeNull());
  });

  it('works for an assistant account and shows a refusal for changes', async () => {
    const { panel, calls } = await open(base('assistant'));
    const before = calls.length;
    await say('delete customer Ahmed');
    expect(await within(panel).findByText(/I can’t do that one/)).toBeInTheDocument();
    expect(calls).toHaveLength(before);
  });

  const paying = () => ({
    ...base(),
    'GET /customers': { body: { items: [ahmedKhan], total: 1 } },
    'POST /payments': { status: 201, body: { payments: [], credit_created_paise: 0 } },
  });
  const posts = (calls: { key: string }[]) => calls.filter((c) => c.key === 'POST /payments');

  it('saves a payment only when Confirm is pressed, once', async () => {
    const { panel, calls } = await open(paying());
    await say('Ahmed Khan paid 500');
    const confirm = await within(panel).findByRole('button', { name: 'Confirm' });
    expect(posts(calls)).toHaveLength(0);

    await userEvent.click(confirm);
    expect(
      await within(panel).findByText('Recorded ₹500 received from Ahmed Khan (Bus Stand).'),
    ).toBeInTheDocument();
    expect(posts(calls)).toHaveLength(1);
    const sent = calls.find((c) => c.key === 'POST /payments')!.init!;
    expect(JSON.parse(sent.body as string)).toMatchObject({ customer_id: 2, amount_rupees: 500 });
    expect((sent.headers as Record<string, string>)['Idempotency-Key']).toBeTruthy();
    expect(within(panel).queryByRole('button', { name: 'Confirm' })).toBeNull();
  });

  it('the Cancel button saves nothing and removes both buttons', async () => {
    const { panel, calls } = await open(paying());
    await say('Ahmed Khan paid 500');
    await userEvent.click(await within(panel).findByRole('button', { name: 'Cancel' }));
    expect(await within(panel).findByText('Cancelled. Nothing was saved.')).toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: 'Confirm' })).toBeNull();
    expect(posts(calls)).toHaveLength(0);
  });
});
