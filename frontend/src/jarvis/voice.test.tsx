import { act, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../routes';
import { job, reference } from '../test/fixtures';
import { renderApp, session, stubApi } from '../test/utils';
import { calledByName, normalize, parseCommand } from './parse';
import { listen, record, segmenter } from './voice';

// the microphone itself is the browser's: replaced here, the rest of ./voice is real
vi.mock('./voice', async (original) => ({
  ...(await original<typeof import('./voice')>()),
  record: vi.fn(),
  listen: vi.fn(),
}));

describe('"Hey Jarvis"', () => {
  it.each(['Hey Jarvis, who owes us money?', 'hey, Jarves who owes us money', 'हे जार्विस, किसका बकाया है'])(
    'is recognised in "%s"',
    (heard) => {
      expect(calledByName(normalize(heard))).toBe(true);
      expect(parseCommand(heard).kind).toBe('dues');
    },
  );

  it.each(['who owes us money', 'I told Jarvis yesterday', 'confirm'])('is not heard in "%s"', (heard) => {
    expect(calledByName(normalize(heard))).toBe(false);
  });
});

describe('where a sentence ends', () => {
  const run = (levels: number[]) => {
    const hear = segmenter();
    return levels.map((level, i) => hear(level, i * 100)).filter(Boolean);
  };
  const quiet = (ticks: number) => Array<number>(ticks).fill(0.001);
  const loud = (ticks: number) => Array<number>(ticks).fill(0.2);

  it('sends after speech and then a pause', () => {
    expect(run([...quiet(5), ...loud(8), ...quiet(12)])).toEqual(['send']);
  });

  it('keeps waiting through a short breath', () => {
    expect(run([...loud(8), ...quiet(5), ...loud(5)])).toEqual([]);
  });

  it('throws away silence and single knocks', () => {
    expect(run([...quiet(10), ...loud(1), ...quiet(35)])).toEqual(['drop']);
  });

  it('does not record for ever in a noisy room', () => {
    expect(run(loud(130))).toEqual(['send']);
  });
});

describe('talking to JARVIS', () => {
  const ahmed = { id: 2, name: 'Ahmed Khan', place: 'Bus Stand', phone: null };
  let words = '';
  let now = 0;
  let transcribing = 0; // how long the voice program takes, on the faked clock
  const stop = vi.fn();
  let clip: (audio: Blob) => void;

  const routes = (running = true) => ({
    'GET /me': { body: session('owner') },
    'GET /reference': { body: reference },
    'GET /jobs': { body: { items: [job()], total: 1 } },
    'GET /customers': { body: { items: [ahmed], total: 1 } },
    'GET /customers/2': {
      body: { ...ahmed, outstanding_paise: 90_000, credit_paise: 0, open_orders: [] },
    },
    'POST /payments': { status: 201, body: {} },
    ...(running
      ? {
          'GET http://127.0.0.1:8765/health': { body: { ok: true } },
          'POST http://127.0.0.1:8765/transcribe': () => {
            now += transcribing;
            return { body: { text: words } };
          },
        }
      : {}),
  });

  beforeEach(() => {
    now = 1_000_000;
    transcribing = 0;
    vi.spyOn(Date, 'now').mockImplementation(() => now);
    vi.stubGlobal('MediaRecorder', class {});
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: vi.fn() },
    });
    vi.mocked(record).mockImplementation(async (onClip) => {
      clip = onClip;
      return stop;
    });
    vi.mocked(listen).mockImplementation(async (onClip) => {
      clip = onClip;
      return stop;
    });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.clearAllMocks();
    vi.restoreAllMocks();
    localStorage.clear();
    Reflect.deleteProperty(navigator, 'mediaDevices');
  });

  async function open(running = true) {
    const api = stubApi(routes(running));
    renderApp(<AppRoutes />, { route: '/orders' });
    await screen.findByRole('heading', { level: 1, name: 'Orders' });
    await userEvent.click(screen.getByRole('button', { name: 'JARVIS' }));
    return { ...api, panel: () => screen.getByRole('complementary', { name: 'JARVIS' }) };
  }
  const say = async (text: string) => {
    words = text;
    await act(async () => clip(new Blob(['x'], { type: 'audio/webm' })));
  };

  it('records between Speak and Stop, then answers what was said', async () => {
    const { panel, calls } = await open();
    await userEvent.click(await within(panel()).findByRole('button', { name: 'Speak' }));
    await userEvent.click(within(panel()).getByRole('button', { name: 'Stop' }));
    expect(stop).toHaveBeenCalled();
    await say('help');
    expect(await within(panel()).findByText(/Ask about customers, balances, credit/)).toBeInTheDocument();
    const sent = calls.find((c) => c.key === 'POST http://127.0.0.1:8765/transcribe')!.init!;
    expect(sent.credentials).toBe('omit');
    expect(calls.find((c) => c.init === sent)!.url).toBe('http://127.0.0.1:8765/transcribe');
  });

  it('tells the voice program which language to expect, and remembers it', async () => {
    const { panel, calls } = await open();
    const choice = await within(panel()).findByRole('combobox', { name: 'I speak' });
    await userEvent.selectOptions(choice, 'Hindi or Urdu');
    await userEvent.click(within(panel()).getByRole('button', { name: 'Speak' }));
    await say('help');
    const sent = calls.find((c) => c.key === 'POST http://127.0.0.1:8765/transcribe')!;
    expect(sent.url).toBe('http://127.0.0.1:8765/transcribe?language=hi');
    expect(localStorage.getItem('jarvis.language')).toBe('hi');
  });

  it('says how to turn voice on when the voice program is not running', async () => {
    const { panel } = await open(false);
    expect(await within(panel()).findByText(/start the JARVIS voice program/)).toBeInTheDocument();
    expect(within(panel()).queryByRole('button', { name: 'Speak' })).toBeNull();
  });

  it('hands-free ignores talk that does not call it, and answers when called, even closed', async () => {
    const { panel } = await open();
    await userEvent.click(await within(panel()).findByRole('checkbox', { name: 'Listen for “Hey Jarvis”' }));
    await userEvent.click(within(panel()).getByRole('button', { name: 'Close JARVIS' }));
    expect(screen.getByRole('button', { name: /microphone on/ })).toBeInTheDocument();

    await say('who owes us money');
    expect(screen.queryByRole('complementary', { name: 'JARVIS' })).toBeNull();
    await say('Hey Jarvis, help');
    expect(await within(panel()).findByText(/Ask about customers, balances, credit/)).toBeInTheDocument();
    expect(within(panel()).queryByText('You: who owes us money')).toBeNull();
  });

  it('hands-free takes a bare "confirm" only while a change is waiting', async () => {
    const { panel, calls } = await open();
    const posts = () => calls.filter((c) => c.key === 'POST /payments');
    await userEvent.click(await within(panel()).findByRole('checkbox', { name: 'Listen for “Hey Jarvis”' }));

    await say('confirm');
    expect(within(panel()).queryByText(/nothing waiting/i)).toBeNull();
    await say('Hey Jarvis, Ahmed Khan paid 500');
    await within(panel()).findByText(/Record ₹500 received from Ahmed Khan/);
    await say('pass me the hammer'); // other talk must neither save nor drop it
    expect(posts()).toHaveLength(0);
    await say('Confirm.');
    await within(panel()).findByText(/Recorded ₹500 received from Ahmed Khan/);
    expect(posts()).toHaveLength(1);
  });

  it.each([
    ['said in time counts, however long it takes to write down', 10_000, 40_000, 1],
    ['said a minute later is too late', 60_000, 0, 0],
  ])('hands-free "confirm" %s', async (_, after, takes, saved) => {
    const { panel, calls } = await open();
    await userEvent.click(await within(panel()).findByRole('checkbox', { name: 'Listen for “Hey Jarvis”' }));
    await say('Hey Jarvis, Ahmed Khan paid 500');
    await within(panel()).findByText(/Record ₹500 received from Ahmed Khan/);
    now += after;
    transcribing = takes;
    await say('confirm');
    expect(calls.filter((c) => c.key === 'POST /payments')).toHaveLength(saved);
  });

  it('says how to talk hands-free once it is listening', async () => {
    const { panel } = await open();
    await userEvent.click(await within(panel()).findByRole('checkbox', { name: 'Listen for “Hey Jarvis”' }));
    expect(within(panel()).getByText(/Start each sentence with “Hey Jarvis”/)).toBeInTheDocument();
  });

  it('stops the microphone when hands-free is switched off', async () => {
    const { panel } = await open();
    const box = await within(panel()).findByRole('checkbox', { name: 'Listen for “Hey Jarvis”' });
    await userEvent.click(box);
    await userEvent.click(box);
    expect(stop).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: 'JARVIS' })).toBeInTheDocument();
  });
});
