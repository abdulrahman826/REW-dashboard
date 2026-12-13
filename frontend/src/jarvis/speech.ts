/**
 * Reading replies aloud with a voice installed on this computer. Some browsers also list voices that send the text
 * to an online service; those are never used, so a customer's balance does not leave the computer.
 */
export function localVoice(): SpeechSynthesisVoice | null {
  const local = (window.speechSynthesis?.getVoices() ?? []).filter((v) => v.localService);
  return local.find((v) => v.lang === 'en-IN') ?? local.find((v) => v.lang.startsWith('en')) ?? null;
}

/** "₹1,25,000" -> "125000 rupees": voices read the symbol and Indian grouping badly. */
export const speakable = (text: string) =>
  text.replace(/₹\s?(\d+(?:,\d+)*(?:\.\d+)?)/g, (_, figure: string) => `${figure.replace(/,/g, '')} rupees`);

export function speak(text: string): void {
  const voice = localVoice();
  if (!voice) return;
  const utterance = new SpeechSynthesisUtterance(speakable(text));
  utterance.voice = voice;
  utterance.lang = voice.lang;
  window.speechSynthesis.cancel(); // the newest reply replaces one still being read
  window.speechSynthesis.speak(utterance);
}

export const hush = () => window.speechSynthesis?.cancel();
