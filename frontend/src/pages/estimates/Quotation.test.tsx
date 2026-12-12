import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { estimate, estimateAsAssistant, reference } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import Quotation from './Quotation';

afterEach(() => vi.unstubAllGlobals());

const business = {
  name: 'Test Workshop',
  address: '1 Test Road, Test Town',
  phone: '000 000',
  quote_footer: 'Prices valid for 7 days.',
};

function page(role: 'owner' | 'assistant', est = estimate(), ref = { ...reference, business }) {
  stubApi({
    'GET /me': { body: session(role) },
    'GET /reference': { body: ref },
    'GET /estimates/4': { body: role === 'owner' ? est : estimateAsAssistant(est) },
  });
  return renderApp(
    <Routes>
      <Route path="/print/quote/:id" element={<Quotation />} />
    </Routes>,
    { route: '/print/quote/4' },
  );
}
const sheet = () => screen.findByRole('article', { name: 'Quotation' });

describe('Quotation', () => {
  it('prints the business header, customer, date, item row, rounded total, footer and the not-an-invoice mark', async () => {
    page('owner');
    const doc = await sheet();
    expect(within(doc).getByText('Test Workshop')).toBeInTheDocument();
    expect(within(doc).getByText('1 Test Road, Test Town')).toBeInTheDocument();
    expect(within(doc).getByText('000 000')).toBeInTheDocument();
    expect(within(doc).getByText(/Test Customer A/)).toBeInTheDocument();
    expect(within(doc).getByText(/20-Oct-2026/)).toBeInTheDocument();
    expect(within(doc).getByText('Estimate - not an invoice')).toBeInTheDocument();
    const headers = within(doc)
      .getAllByRole('columnheader')
      .map((h) => h.textContent);
    expect(headers).toEqual(['Size', 'Thickness', 'Pieces', 'Estimated weight', 'Total']);
    const row = within(doc).getAllByRole('row')[1]!;
    const cells = within(row)
      .getAllByRole('cell')
      .map((c) => c.textContent);
    expect(cells).toEqual(['H 9 × W 88 in', '3 mm', '2', '17.598 kg', '₹3,520']);
    expect(document.body.textContent).not.toMatch(/per kg|₹200/i);
    expect(within(doc).getByText(/rounded to whole rupees/i)).toBeInTheDocument();
    expect(within(doc).getByText('Prices valid for 7 days.')).toBeInTheDocument();
  });

  it('contains no cost, margin, scrap, density, rate or loss content, nor the numbers of owner-only fields', async () => {
    page('owner');
    const doc = await sheet();
    const text = document.body.textContent ?? '';
    expect(text).not.toMatch(/\b(cost|margin|scrap|density|rates?|profit|loss|sheet)\b/i);
    for (const forbidden of [
      '2,171',
      '2171.51', // material cost
      '1,348',
      '1348.03', // margin
      '251.97', // estimated scrap value
      '1,600', // margin including scrap
      '86.37', // sheet cost
      '33.41', // scrap rate
      '8.2', // density
      '25.140',
      '25.1395', // total weight
      '7.542',
      '7.5418', // loss weight
      'Internal note', // the internal note is never printed
    ]) {
      expect(text, forbidden).not.toContain(forbidden);
    }
    expect(doc.textContent).not.toMatch(/30 ?%/);
  });

  it('the assistant gets the same quotation from the masked estimate', async () => {
    page('assistant');
    const doc = await sheet();
    expect(within(doc).getByText('₹3,520')).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/\b(cost|margin|scrap|density|profit)\b/i);
  });

  it('rounds half up from the exact decimal string', async () => {
    page('owner', estimate({ results: { ...estimate().results, sell_value: '1000.50000000' } }));
    const doc = await sheet();
    expect(within(doc).getByText('₹1,001')).toBeInTheDocument();
  });

  it('omits the customer line when the estimate has no customer', async () => {
    page('owner', estimate({ customer: null, customer_id: null }));
    const doc = await sheet();
    expect(within(doc).queryByText(/Customer:/)).not.toBeInTheDocument();
  });

  it('empty business name: a hint on screen only (hidden in print), no empty header in the document', async () => {
    page('owner', estimate(), { ...reference, business: { ...business, name: '' } });
    const doc = await sheet();
    const hint = screen.getByText(/business name is not set/i);
    expect(hint.closest('.no-print')).not.toBeNull();
    expect(doc).not.toContainElement(hint);
    expect(within(doc).queryByText('Test Workshop')).not.toBeInTheDocument();
  });

  it('screen controls are hidden in print and Print opens the print dialog', async () => {
    const user = userEvent.setup();
    const print = vi.fn();
    vi.stubGlobal('print', print);
    page('owner');
    await sheet();
    const print_ = screen.getByRole('button', { name: 'Print' });
    expect(print_.closest('.no-print')).not.toBeNull();
    expect(screen.getByRole('link', { name: 'Back to estimate' }).closest('.no-print')).not.toBeNull();
    await user.click(print_);
    expect(print).toHaveBeenCalledTimes(1);
  });

  it('a missing estimate says so', async () => {
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /reference': { body: reference },
      'GET /estimates/4': { status: 404, body: { detail: 'estimate 4 not found' } },
    });
    renderApp(
      <Routes>
        <Route path="/print/quote/:id" element={<Quotation />} />
      </Routes>,
      { route: '/print/quote/4' },
    );
    expect(await screen.findByText(/not found/i)).toBeInTheDocument();
  });
});
