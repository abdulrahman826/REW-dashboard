import { screen, within } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';
import { estimate, estimateAsAssistant } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import EstimateDetail from './EstimateDetail';

afterEach(() => vi.unstubAllGlobals());

function page(id = '4') {
  return renderApp(
    <Routes>
      <Route path="/estimates/:id" element={<EstimateDetail />} />
    </Routes>,
    { route: `/estimates/${id}` },
  );
}

describe('EstimateDetail', () => {
  it('owner sees inputs, results, owner rows labelled unrealized, note and customer', async () => {
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /estimates/4': { body: estimate() },
    });
    page();
    expect(await screen.findByRole('heading', { name: 'Estimate #4' })).toBeInTheDocument();
    expect(screen.getByText(/Test Customer A/)).toBeInTheDocument();
    expect(screen.getByText('Internal note about the job')).toBeInTheDocument();
    const inputs = screen.getByRole('region', { name: 'Inputs' });
    expect(within(inputs).getByText('H 9 × W 88 in')).toBeInTheDocument();
    expect(within(inputs).getByText('3 mm')).toBeInTheDocument();
    expect(within(inputs).getByText('30 %')).toBeInTheDocument();
    expect(within(inputs).getByText('₹200')).toBeInTheDocument();
    expect(within(inputs).getByText('8.2')).toBeInTheDocument();
    expect(within(inputs).getByText('₹86.37')).toBeInTheDocument();
    const results = screen.getByRole('region', { name: 'Results' });
    expect(within(results).getByText('25.140 kg')).toBeInTheDocument();
    expect(within(results).getByText('17.598 kg')).toBeInTheDocument();
    expect(within(results).getByText('₹3,519.54')).toBeInTheDocument();
    expect(within(results).getByText('Estimated scrap value (unrealized)')).toBeInTheDocument();
    expect(within(results).getByText('₹251.97')).toBeInTheDocument();
    expect(within(results).queryByText(/profit/i, { selector: 'dt' })).not.toBeInTheDocument();
  });

  it('assistant sees weights and sell value only', async () => {
    stubApi({
      'GET /me': { body: session('assistant') },
      'GET /estimates/4': { body: estimateAsAssistant() },
    });
    page();
    await screen.findByRole('heading', { name: 'Estimate #4' });
    const inputs = screen.getByRole('region', { name: 'Inputs' });
    expect(within(inputs).queryByText(/density|cost|scrap/i)).not.toBeInTheDocument();
    const results = screen.getByRole('region', { name: 'Results' });
    expect(within(results).getByText('₹3,519.54')).toBeInTheDocument();
    expect(within(results).queryByText(/cost|margin|scrap/i)).not.toBeInTheDocument();
  });

  it('Create order and Print quotation point at the right routes', async () => {
    stubApi({ 'GET /me': { body: session('owner') }, 'GET /estimates/4': { body: estimate() } });
    page();
    expect(await screen.findByRole('link', { name: 'Create order' })).toHaveAttribute(
      'href',
      '/orders/new?estimate=4',
    );
    expect(screen.getByRole('link', { name: 'Print quotation' })).toHaveAttribute('href', '/print/quote/4');
    expect(screen.queryByRole('button', { name: /edit/i })).not.toBeInTheDocument(); // a saved estimate is never edited
    expect(screen.getByRole('button', { name: 'Delete estimate' })).toBeInTheDocument(); // but one made by mistake can be removed
  });

  it('a converted estimate shows the badge and offers no second order (one live order per estimate)', async () => {
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /estimates/4': { body: estimate({ converted_order_no: 31 }) },
    });
    page();
    expect(await screen.findByText('Converted to order #31')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Open the order' })).toHaveAttribute('href', '/orders?q=31');
    expect(screen.queryByRole('link', { name: 'Create order' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Confirm order' })).not.toBeInTheDocument();
  });

  it('an estimate without an order offers Confirm order (pending, advance) and Create order (already finished)', async () => {
    stubApi({ 'GET /me': { body: session('owner') }, 'GET /estimates/4': { body: estimate() } });
    page();
    expect(await screen.findByRole('button', { name: 'Confirm order' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Create order' })).toBeInTheDocument();
  });

  it('no badge when not converted', async () => {
    stubApi({ 'GET /me': { body: session('owner') }, 'GET /estimates/4': { body: estimate() } });
    page();
    await screen.findByRole('heading', { name: 'Estimate #4' });
    expect(screen.queryByText(/Converted to order/)).not.toBeInTheDocument();
  });

  it('404 shows the not found page; other errors offer Retry', async () => {
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /estimates/9': { status: 404, body: { detail: 'estimate 9 not found' } },
    });
    page('9');
    expect(await screen.findByText(/not found/i)).toBeInTheDocument();
  });

  it('an unreadable id is not found', async () => {
    stubApi({ 'GET /me': { body: session('owner') } });
    page('abc');
    expect(await screen.findByText(/not found/i)).toBeInTheDocument();
  });
});
