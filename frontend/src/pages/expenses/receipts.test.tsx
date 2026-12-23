import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useAuth } from '../../auth/AuthContext';
import { renderApp, session, stubApi } from '../../test/utils';
import { ExpenseAttachments } from './ExpenseAttachments';
import { RecurringCard } from './RecurringCard';

afterEach(() => vi.unstubAllGlobals());

const bodyOf = (calls: { key: string; init?: RequestInit }[], key: string) => {
  const c = calls.find((x) => x.key === key);
  return c ? (JSON.parse(String(c.init?.body ?? 'null')) as Record<string, unknown>) : null;
};
const att = {
  id: 4,
  entity: 'expense',
  entity_id: 7,
  filename: 'bill.pdf',
  mime: 'application/pdf',
  size_bytes: 2048,
  added_by: 'assistant-test',
  added_at: null,
};
function Gate({ children }: { children: React.ReactNode }) {
  return useAuth().loading ? null : <>{children}</>;
}

describe('Receipts', () => {
  it('lists receipts as download links; a worker can add but not remove', async () => {
    stubApi({
      'GET /me': { body: session('assistant') },
      'GET /expenses/7/attachments': { body: { items: [att] } },
    });
    renderApp(
      <Gate>
        <ExpenseAttachments expenseId={7} locked={false} />
      </Gate>,
    );
    const link = await screen.findByRole('link', { name: 'bill.pdf' });
    expect(link).toHaveAttribute('href', '/api/attachments/4/download');
    expect(screen.getByLabelText('Attach a receipt')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Remove/ })).not.toBeInTheDocument();
  });

  it('the owner removes a receipt only with a reason', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /expenses/7/attachments': { body: { items: [att] } },
      'POST /attachments/4/void': { body: { id: 4, removed: true } },
    });
    renderApp(
      <Gate>
        <ExpenseAttachments expenseId={7} locked={false} />
      </Gate>,
    );
    await user.click(await screen.findByRole('button', { name: 'Remove bill.pdf' }));
    const dialog = await screen.findByRole('dialog', { name: 'Remove receipt' });
    await user.type(within(dialog).getByLabelText(/Reason/), 'wrong file');
    await user.click(within(dialog).getByRole('button', { name: 'Remove' }));
    await waitFor(() => expect(bodyOf(calls, 'POST /attachments/4/void')).toEqual({ reason: 'wrong file' }));
  });

  it('refuses a file of the wrong type or over 3 MB before sending anything, and sends a good one as base64 with a key', async () => {
    const user = userEvent.setup({ applyAccept: false });
    const { calls } = stubApi({
      'GET /me': { body: session('assistant') },
      'GET /expenses/7/attachments': { body: { items: [] } },
      'POST /expenses/7/attachments': { status: 201, body: att },
    });
    renderApp(
      <Gate>
        <ExpenseAttachments expenseId={7} locked={false} />
      </Gate>,
    );
    const input = await screen.findByLabelText('Attach a receipt');
    await user.upload(input, new File(['x'], 'run.exe', { type: 'application/x-msdownload' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Only PDF, JPEG and PNG');
    const big = new File([new Uint8Array(3 * 1024 * 1024 + 1)], 'big.pdf', { type: 'application/pdf' });
    await user.upload(input, big);
    expect(await screen.findByRole('alert')).toHaveTextContent('larger than 3 MB');
    expect(calls.some((c) => c.key === 'POST /expenses/7/attachments')).toBe(false);
    await user.upload(input, new File(['%PDF-1.4 hi'], 'ok.pdf', { type: 'application/pdf' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /expenses/7/attachments')).toMatchObject({
        filename: 'ok.pdf',
        data_base64: btoa('%PDF-1.4 hi'),
      }),
    );
    expect(
      JSON.stringify(calls.find((c) => c.key === 'POST /expenses/7/attachments')?.init?.headers),
    ).toMatch(/Idempotency-Key/i);
  });

  it('an empty file is refused in plain words', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      'GET /me': { body: session('assistant') },
      'GET /expenses/7/attachments': { body: { items: [] } },
    });
    renderApp(
      <Gate>
        <ExpenseAttachments expenseId={7} locked={false} />
      </Gate>,
    );
    await user.upload(
      await screen.findByLabelText('Attach a receipt'),
      new File([], 'empty.pdf', { type: 'application/pdf' }),
    );
    expect(await screen.findByText('The file is empty.')).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'POST /expenses/7/attachments')).toBe(false);
  });

  it('a voided expense takes no new receipt', async () => {
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /expenses/7/attachments': { body: { items: [] } },
    });
    renderApp(
      <Gate>
        <ExpenseAttachments expenseId={7} locked />
      </Gate>,
    );
    await screen.findByText('No receipt attached.');
    expect(screen.queryByLabelText('Attach a receipt')).not.toBeInTheDocument();
  });
});

describe('Recurring expenses', () => {
  const cats = {
    items: [{ id: 5, name: 'Rent', kind: 'ordinary', active: true, is_system: true, entries: 0 }],
  };
  it('nothing is created until the button is pressed, then the counts are reported', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /recurring-expenses': {
        body: {
          items: [
            {
              id: 1,
              category_id: 5,
              description: 'Workshop rent',
              amount_paise: 800000,
              day_of_month: 5,
              active: true,
            },
          ],
        },
      },
      'GET /expense-categories': { body: cats },
      'POST /recurring-expenses/generate': { body: { created: [{ id: 9 }], existing: 2 } },
    });
    renderApp(
      <Gate>
        <RecurringCard />
      </Gate>,
    );
    expect(await screen.findByText(/Workshop rent \(Rent\)/)).toHaveTextContent('₹8,000 on day 5');
    expect(calls.some((c) => c.key === 'POST /recurring-expenses/generate')).toBe(false);
    const month = screen.getByLabelText('Month');
    await user.click(screen.getByRole('button', { name: /Create this month's entries/ }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /recurring-expenses/generate')).toEqual({
        month: (month as HTMLInputElement).value,
      }),
    );
    expect(await screen.findByText('Created 1, already there 2')).toBeInTheDocument();
  });

  it('says what is wrong instead of doing nothing', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /recurring-expenses': { body: { items: [] } },
      'GET /expense-categories': { body: cats },
      'POST /recurring-expenses': { status: 201, body: {} },
    });
    renderApp(
      <Gate>
        <RecurringCard />
      </Gate>,
    );
    const form = await screen.findByRole('form', { name: 'Add a recurring expense' });
    const day = within(form).getByLabelText(/^Day of the month/);
    await user.clear(day);
    await user.type(day, '31');
    await user.click(within(form).getByRole('button', { name: 'Add recurring expense' }));
    for (const message of [
      'Choose a category',
      'Enter a description',
      'Enter an amount above 0',
      'Enter a day from 1 to 28',
    ])
      expect(within(form).getByText(message)).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'POST /recurring-expenses')).toBe(false);
  });

  it('adds a template with the amount as a decimal string', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /recurring-expenses': { body: { items: [] } },
      'GET /expense-categories': { body: cats },
      'POST /recurring-expenses': { status: 201, body: {} },
    });
    renderApp(
      <Gate>
        <RecurringCard />
      </Gate>,
    );
    const form = await screen.findByRole('form', { name: 'Add a recurring expense' });
    await user.selectOptions(await within(form).findByLabelText(/^Category/), '5');
    await user.type(within(form).getByLabelText(/^Description/), 'Internet');
    await user.type(within(form).getByLabelText(/^Amount/), '999.50');
    const day = within(form).getByLabelText(/^Day of the month/);
    await user.clear(day);
    await user.type(day, '3');
    await user.click(within(form).getByRole('button', { name: 'Add recurring expense' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /recurring-expenses')).toEqual({
        category_id: 5,
        description: 'Internet',
        amount_rupees: '999.50',
        day_of_month: 3,
      }),
    );
  });
});
