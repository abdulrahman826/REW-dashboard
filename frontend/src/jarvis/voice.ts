/**
 * Speaking to JARVIS. The browser records; the clip goes to the voice program on this same computer
 * (voice/server.py) and comes back as words. It goes nowhere else and carries no login.
 */
const SERVICE = 'http://127.0.0.1:8765';

export const canRecord = () => Boolean(navigator.mediaDevices?.getUserMedia) && 'MediaRecorder' in window;

export async function voiceReady(): Promise<boolean> {
  try {
    return (await fetch(`${SERVICE}/health`, { credentials: 'omit' })).ok;
  } catch {
    return false; // not running
  }
}

/** '' lets the program work the language out, which takes about twice as long. */
export type Language = '' | 'en' | 'hi';

export async function transcribe(clip: Blob, language: Language): Promise<string> {
  const response = await fetch(`${SERVICE}/transcribe${language ? `?language=${language}` : ''}`, {
    method: 'POST',
    headers: { 'Content-Type': clip.type || 'audio/webm' },
    body: clip,
    credentials: 'omit',
  });
  if (!response.ok) throw new Error(`voice program answered ${response.status}`);
  return ((await response.json()) as { text: string }).text.trim();
}

type Stop = () => void;

/** Push to talk. Resolves once the microphone is live; the returned function stops it and hands over the clip. */
export async function record(onClip: (clip: Blob) => void): Promise<(keep?: boolean) => void> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const recorder = new MediaRecorder(stream);
  const parts: Blob[] = [];
  let keeping = true;
  recorder.ondataavailable = (e) => parts.push(e.data);
  recorder.onstop = () => {
    stream.getTracks().forEach((track) => track.stop());
    if (keeping) onClip(new Blob(parts, { type: recorder.mimeType }));
  };
  recorder.start();
  const stop = (keep = true) => {
    keeping = keep;
    clearTimeout(limit);
    if (recorder.state !== 'inactive') recorder.stop();
  };
  const limit = setTimeout(stop, 30_000); // forgotten: stop by itself
  return stop;
}

/** Loudness above which someone is talking. Raise it if a noisy workshop keeps JARVIS listening. */
export const LOUD = 0.02;

/** Fed the loudness ten times a second, says when a stretch of audio is a sentence to send, or silence to drop. */
export function segmenter() {
  let began: number | null = null;
  let loud = 0;
  let lastLoud = 0;
  return (level: number, now: number): 'send' | 'drop' | null => {
    began ??= now;
    if (level > LOUD) {
      loud++;
      lastLoud = now;
    }
    const age = now - began;
    const speech = loud >= 3; // a single knock is not
    const verdict =
      speech && (now - lastLoud > 900 || age > 12_000)
        ? 'send'
        : !speech && age > 4000 && level <= LOUD
          ? 'drop'
          : null;
    if (verdict) {
      began = null;
      loud = 0;
    }
    return verdict;
  };
}

/** Hands-free: hands over each sentence heard until stopped. `deaf` is true while JARVIS is busy or talking. */
export async function listen(onClip: (clip: Blob) => void, deaf: () => boolean): Promise<Stop> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true },
  });
  const context = new AudioContext();
  void context.resume();
  const analyser = context.createAnalyser();
  context.createMediaStreamSource(stream).connect(analyser);
  const samples = new Float32Array(analyser.fftSize);

  // always recording, so the first syllable is not lost; silence is thrown away
  let recorder: MediaRecorder;
  let hear = segmenter();
  let spoiled = false;
  let keeping = false;
  const begin = () => {
    const own = new MediaRecorder(stream);
    const parts: Blob[] = [];
    own.ondataavailable = (e) => parts.push(e.data);
    own.onstop = () => {
      if (keeping) onClip(new Blob(parts, { type: own.mimeType }));
    };
    own.start();
    recorder = own;
    hear = segmenter();
  };
  const cut = (keep: boolean) => {
    keeping = keep;
    recorder.stop();
  };
  begin();
  const timer = setInterval(() => {
    if (deaf()) {
      spoiled = true; // it may have recorded JARVIS itself
      return;
    }
    analyser.getFloatTimeDomainData(samples);
    const level = Math.sqrt(samples.reduce((sum, v) => sum + v * v, 0) / samples.length);
    const verdict = spoiled ? 'drop' : hear(level, performance.now());
    if (!verdict) return;
    spoiled = false;
    cut(verdict === 'send');
    // the stopped recorder delivers its clip a moment later, still reading `keeping`
    recorder.addEventListener('stop', begin, { once: true });
  }, 100);

  return () => {
    clearInterval(timer);
    keeping = false;
    if (recorder.state !== 'inactive') recorder.stop();
    stream.getTracks().forEach((track) => track.stop());
    void context.close();
  };
}
