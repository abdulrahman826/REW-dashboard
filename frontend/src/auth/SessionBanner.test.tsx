import { act, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { stubApi, renderApp, session } from '../test/utils';
import { SessionBanner } from './SessionBanner';

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function Page() {
  const [text, setText] = useState('');
  return (
    <>
      <SessionBanner />
      <label>
        Half-written note
        <input value={text} onChange={(e) => setText(e.target.value)} />
      </label>
    </>
  );
}

describe('SessionBanner', () => {
  it('warns 5 minutes before the end, then asks for the password without losing the page', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] });
    const start = Date.now();
    const iso = (ms: number) => new Date(start + ms).toISOString();
    stubApi({
      'GET /me': { body: session('assistant', iso(6 * 60_000)) },
      'POST /login': { body: session('assistant', iso(12 * 3600_000)) },
    });
    renderApp(<Page />);
    const note = await screen.findByLabelText('Half-written note');
    await userEvent.type(note, 'draft text', { delay: null });
    expect(screen.queryByRole('status')).not.toBeInTheDocument();

    await act(() => vi.advanceTimersByTimeAsync(90_000)); // 4.5 minutes left
    expect(screen.getByRole('status')).toHaveTextContent(/session ends in 5 min/i);

    await act(() => vi.advanceTimersByTimeAsync(5 * 60_000)); // expired
    expect(screen.getByRole('dialog', { name: 'Session ended' })).toBeInTheDocument();
    expect(screen.getByLabelText('Half-written note')).toHaveValue('draft text');

    await userEvent.type(screen.getByLabelText('Password'), 'a-throwaway-pass', { delay: null });
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }));
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Half-written note')).toHaveValue('draft text');
  });

  it('shows a wrong-password message inside the dialog', async () => {
    stubApi({
      'GET /me': { body: session('assistant', new Date(Date.now() - 1000).toISOString()) },
      'POST /login': { status: 401, body: { detail: 'wrong username or password' } },
    });
    renderApp(<Page />);
    await userEvent.type(await screen.findByLabelText('Password'), 'nope');
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong username or password.');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });
});
