import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../routes';
import { job, reference } from '../test/fixtures';
import { renderApp, session, stubApi } from '../test/utils';
import { localVoice, speak, speakable } from './speech';

const online = { name: 'Online Natural', lang: 'en-IN', localService: false };
const installed = { name: 'David', lang: 'en-US', localService: true };

function browserVoices(...voices: object[]) {
  const synth = { getVoices: () => voices, speak: vi.fn(), cancel: vi.fn() };
  vi.stubGlobal('speechSynthesis', synth);
  vi.stubGlobal(
    'SpeechSynthesisUtterance',
    class {
      constructor(public text: string) {}
    },
  );
  return synth;
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe('reading aloud', () => {
  it('uses only a voice installed on the computer', () => {
    browserVoices(online, installed);
    expect(localVoice()?.name).toBe('David');
  });

  it('stays silent when the only voices are online ones', () => {
    const synth = browserVoices(online);
    speak('hello');
    expect(synth.speak).not.toHaveBeenCalled();
  });

  it('says money as rupees', () => {
    expect(speakable('Ahmed owes ₹1,25,000.')).toBe('Ahmed owes 125000 rupees.');
  });

  const open = async () => {
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /reference': { body: reference },
      'GET /jobs': { body: { items: [job()], total: 1 } },
    });
    renderApp(<AppRoutes />, { route: '/orders' });
    await screen.findByRole('heading', { level: 1, name: 'Orders' });
    await userEvent.click(screen.getByRole('button', { name: 'JARVIS' }));
    return screen.getByRole('complementary', { name: 'JARVIS' });
  };

  it('is off until switched on, then reads each reply', async () => {
    const synth = browserVoices(installed);
    const panel = await open();
    const box = within(panel).getByRole('textbox', { name: 'Ask JARVIS' });
    await userEvent.type(box, 'help{Enter}');
    expect(synth.speak).not.toHaveBeenCalled();

    await userEvent.click(within(panel).getByRole('checkbox', { name: 'Read replies aloud' }));
    await userEvent.type(box, 'delete customer Ahmed{Enter}');
    await within(panel).findByText(/I can’t do that one/);
    expect(synth.speak).toHaveBeenCalledTimes(1);
    expect(synth.speak.mock.calls[0]![0].text).toMatch(/^I can’t do that one/);
  });

  it('offers no switch without an installed voice', async () => {
    browserVoices(online);
    const panel = await open();
    expect(within(panel).queryByRole('checkbox')).toBeNull();
  });
});
