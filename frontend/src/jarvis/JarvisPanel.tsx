/**
 * The JARVIS button in the header and its side panel. Display only: what a message means and what is looked up
 * is decided in ./assistant. The conversation lives here, so it survives closing the panel and changing page,
 * and is gone on logout or reload.
 */
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import { Spinner } from '../components/Spinner';
import type { Post } from './actions';
import {
  answersConfirmation,
  choose,
  EXAMPLES,
  respond,
  type Get,
  type Pending,
  type Reply,
  type Turn,
} from './assistant';
import { calledByName, normalize } from './parse';
import { hush, localVoice, speak } from './speech';
import { canRecord, listen, record, transcribe, voiceReady, type Language } from './voice';

type Line = { said: string } | { reply: Reply };

const get: Get = (path, params) => api.get(path, params);
const post: Post = (path, body, idempotencyKey) => api.post(path, body, { idempotencyKey });

export function Jarvis() {
  const [open, setOpen] = useState(false);
  const [lines, setLines] = useState<Line[]>([]);
  const [pending, setPending] = useState<Pending | null>(null);
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState('');
  const [hasVoice, setHasVoice] = useState(() => localVoice() !== null);
  // off until asked for: replies carry customers' balances
  const [aloud, setAloud] = useState(() => localStorage.getItem('jarvis.speak') === 'on');
  // speaking to it: whether the voice program answers, and what the microphone is doing
  const [service, setService] = useState<boolean | null>(null);
  const [recording, setRecording] = useState(false);
  const [handsFree, setHandsFree] = useState(false);
  const [hearing, setHearing] = useState(false);
  const [language, setLanguage] = useState<Language>(() => {
    const saved = localStorage.getItem('jarvis.language');
    return saved === 'en' || saved === 'hi' ? saved : '';
  });
  const stopRecording = useRef<((keep?: boolean) => void) | null>(null);
  const stopListening = useRef<(() => void) | null>(null);
  const gone = useRef(false);
  const askedAt = useRef(0);
  const deaf = useRef(false);
  const onClip = useRef<(clip: Blob, byItself: boolean) => void>(() => {});
  const queryClient = useQueryClient();
  const toggle = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const log = useRef<HTMLUListElement>(null);

  // the browser may load its voices after the page
  useEffect(() => {
    const update = () => setHasVoice(localVoice() !== null);
    window.speechSynthesis?.addEventListener?.('voiceschanged', update);
    return () => {
      window.speechSynthesis?.removeEventListener?.('voiceschanged', update);
      hush(); // logging out stops it mid-sentence
    };
  }, []);

  useEffect(() => {
    if (open) input.current?.focus();
  }, [open]);
  // asked again on each opening until the program answers, so starting it later needs no reload
  useEffect(() => {
    if (open && !service && canRecord()) void voiceReady().then(setService);
  }, [open, service]);
  // the microphone never outlives the login
  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
      stopRecording.current?.(false);
      stopListening.current?.();
    };
  }, []);
  useEffect(() => {
    log.current?.lastElementChild?.scrollIntoView?.({ block: 'nearest' });
  }, [lines, open]);

  async function run(said: string, work: () => Promise<Turn>) {
    setLines((l) => [...l, { said }]);
    setBusy(true);
    input.current?.focus();
    const turn = await work(); // never throws: a failure comes back as a reply
    setLines((l) => [...l, { reply: turn.reply }]);
    setPending(turn.pending);
    askedAt.current = Date.now();
    if (aloud) speak(turn.reply.confirm ? `${turn.reply.text} Say confirm to save.` : turn.reply.text);
    setBusy(false);
    if (turn.saved) void queryClient.invalidateQueries(); // the screens behind show the old figures
  }

  function send(said: string) {
    const trimmed = said.trim();
    if (!trimmed || busy) return;
    setText('');
    void run(trimmed, () => respond(trimmed, pending, get, undefined, post));
  }

  function problem(message: string) {
    setLines((l) => [...l, { reply: { tone: 'error', text: message } }]);
    setOpen(true);
  }

  async function heard(clip: Blob, byItself: boolean) {
    const spokenAt = Date.now(); // writing it down takes seconds, which must not count against the speaker
    setHearing(true);
    let said: string;
    try {
      said = await transcribe(clip, language);
    } catch {
      if (byItself) void switchListening(false);
      setService(false);
      problem('The voice program did not answer. Check that it is running, or type instead.');
      return;
    } finally {
      setHearing(false);
    }
    if (gone.current) return;
    if (!byItself) {
      if (said) send(said);
      else problem('I didn’t hear anything. Press Speak and try again.');
      return;
    }
    // hands-free hears the whole room: only what calls it, or answers the card on screen just now, is taken
    const words = normalize(said);
    const answering = open && pending?.action && spokenAt - askedAt.current < 30_000;
    if (calledByName(words) || (answering && answersConfirmation(words))) {
      setOpen(true);
      send(said);
    }
  }
  // the recorder calls back later, so it must reach the handler of the latest render
  useEffect(() => {
    onClip.current = (clip, byItself) => void heard(clip, byItself);
    deaf.current = busy || hearing;
  });

  const BLOCKED = 'The microphone is blocked. Allow it for this page from the browser’s address bar.';

  async function toggleRecording() {
    if (stopRecording.current) {
      stopRecording.current();
      stopRecording.current = null;
      setRecording(false);
      return;
    }
    hush(); // do not record JARVIS talking
    try {
      const stop = await record((clip) => {
        stopRecording.current = null;
        setRecording(false);
        onClip.current(clip, false);
      });
      if (gone.current) return stop(false);
      stopRecording.current = stop;
      setRecording(true);
    } catch {
      problem(BLOCKED);
    }
  }

  async function switchListening(on: boolean) {
    stopListening.current?.();
    stopListening.current = null;
    setHandsFree(on);
    if (!on) return;
    try {
      const stop = await listen(
        (clip) => onClip.current(clip, true),
        () => deaf.current || Boolean(window.speechSynthesis?.speaking),
      );
      if (gone.current) return stop();
      stopListening.current = stop;
    } catch {
      setHandsFree(false);
      problem(BLOCKED);
    }
  }

  function close() {
    stopRecording.current?.(false);
    stopRecording.current = null;
    setRecording(false);
    hush();
    setOpen(false);
    toggle.current?.focus();
  }

  // the panel gets out of the way of a form to fill in, and of any page on a phone, where it covers the screen
  function followed(to: string) {
    if (to.startsWith('/orders/new') || window.matchMedia?.('(max-width: 600px)').matches) setOpen(false);
  }

  const panel = (
    // not a dialog: the dashboard stays usable beside it, and its keyboard shortcuts keep working
    <aside
      className="jarvis no-print"
      aria-label="JARVIS"
      onKeyDown={(e) => {
        if (e.key === 'Escape') close();
      }}
    >
      <div className="jarvis-head">
        <h2>JARVIS</h2>
        <button type="button" className="btn" aria-label="Close JARVIS" onClick={close}>
          ✕
        </button>
      </div>
      <div className="jarvis-body">
        {lines.length === 0 ? (
          <>
            <p>Ask about customers, balances, orders or stock, or record a payment. For example:</p>
            <div className="jarvis-choices">
              {EXAMPLES.map((example) => (
                <button key={example} type="button" className="btn" onClick={() => send(example)}>
                  {example}
                </button>
              ))}
            </div>
          </>
        ) : null}
        <div role="log" aria-label="Conversation">
          <ul className="jarvis-log" ref={log}>
            {lines.map((line, i) =>
              'said' in line ? (
                <li key={i} className="jarvis-you">
                  <span className="sr-only">You: </span>
                  {line.said}
                </li>
              ) : (
                <li key={i} className={`jarvis-reply jarvis-${line.reply.tone}`}>
                  <span className="sr-only">JARVIS: </span>
                  <strong>{line.reply.text}</strong>
                  {line.reply.details?.map((detail, n) => (
                    <div key={n}>{detail}</div>
                  ))}
                  {line.reply.choices ? (
                    <div className="jarvis-choices">
                      {line.reply.choices.map((c) => (
                        <button
                          key={c.label}
                          type="button"
                          className="btn"
                          disabled={busy}
                          onClick={() => void run(c.label, () => choose(c))}
                        >
                          {c.label}
                        </button>
                      ))}
                    </div>
                  ) : null}
                  {/* only the change still waiting has live buttons */}
                  {line.reply.confirm && line.reply.confirm === pending?.action && i === lines.length - 1 ? (
                    <div className="jarvis-confirm">
                      <button
                        type="button"
                        className="btn btn-primary"
                        disabled={busy}
                        onClick={() => send('confirm')}
                      >
                        Confirm
                      </button>
                      <button type="button" className="btn" disabled={busy} onClick={() => send('cancel')}>
                        Cancel
                      </button>
                    </div>
                  ) : null}
                  {line.reply.link ? (
                    <Link to={line.reply.link.to} onClick={() => followed(line.reply.link!.to)}>
                      {line.reply.link.label}
                    </Link>
                  ) : null}
                </li>
              ),
            )}
          </ul>
        </div>
        {busy ? <Spinner label="Looking it up" /> : null}
        {hearing ? <Spinner label="Listening to what you said" /> : null}
      </div>
      <form
        className="jarvis-form"
        onSubmit={(e) => {
          e.preventDefault();
          send(text);
        }}
      >
        <input
          ref={input}
          className="control"
          aria-label="Ask JARVIS"
          placeholder="Ask JARVIS"
          autoComplete="off"
          maxLength={200}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <button type="submit" className="btn btn-primary" disabled={busy}>
          Send
        </button>
        {service ? (
          <button
            type="button"
            className="btn"
            aria-pressed={recording}
            disabled={!recording && (busy || hearing || handsFree)}
            onClick={() => void toggleRecording()}
          >
            {recording ? 'Stop' : 'Speak'}
          </button>
        ) : null}
      </form>
      <p className="hint jarvis-note">Nothing is saved until you confirm it.</p>
      {service ? (
        <>
          <label className="jarvis-aloud">
            I speak
            <select
              className="control"
              value={language}
              onChange={(e) => {
                setLanguage(e.target.value as Language);
                localStorage.setItem('jarvis.language', e.target.value);
              }}
            >
              <option value="">Either (slower)</option>
              <option value="en">English</option>
              <option value="hi">Hindi or Urdu</option>
            </select>
          </label>
          <label className="jarvis-aloud">
            <input
              type="checkbox"
              checked={handsFree}
              onChange={(e) => void switchListening(e.target.checked)}
            />
            Listen for “Hey Jarvis”
          </label>
        </>
      ) : service === false ? (
        <p className="hint jarvis-note">
          To talk to JARVIS, start the JARVIS voice program on this computer.
        </p>
      ) : null}
      {handsFree ? (
        <p className="hint jarvis-note">
          Start each sentence with “Hey Jarvis”. “Confirm” and “cancel” also work on their own.
        </p>
      ) : null}
      {hasVoice ? (
        <label className="jarvis-aloud">
          <input
            type="checkbox"
            checked={aloud}
            onChange={(e) => {
              setAloud(e.target.checked);
              localStorage.setItem('jarvis.speak', e.target.checked ? 'on' : 'off');
              if (!e.target.checked) hush();
            }}
          />
          Read replies aloud
        </label>
      ) : null}
    </aside>
  );

  return (
    <>
      <button
        ref={toggle}
        type="button"
        className="btn jarvis-toggle"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <span
          className={`jarvis-dot${busy ? ' busy' : ''}${recording || handsFree ? ' live' : ''}`}
          aria-hidden="true"
        />
        JARVIS
        {recording || handsFree ? <span className="sr-only"> (microphone on)</span> : null}
      </button>
      {open ? createPortal(panel, document.body) : null}
    </>
  );
}
