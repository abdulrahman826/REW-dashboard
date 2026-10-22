import { useEffect, useRef, useState } from 'react';

/**
 * A search box whose value lives in the URL: `text` is what is typed, `commit` runs 300 ms after typing stops.
 * If the URL changes by itself (back button, Clear search) the box follows it unless the person is mid-typing.
 */
export function useSearchBox(urlValue: string, commit: (value: string) => void, delayMs = 300) {
  const [text, setText] = useState(urlValue);
  const [typing, setTyping] = useState(false);
  const [seen, setSeen] = useState(urlValue);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  if (seen !== urlValue) {
    setSeen(urlValue);
    if (!typing) setText(urlValue);
  }
  useEffect(() => () => clearTimeout(timer.current), []);
  const onSearch = (value: string) => {
    setText(value);
    setTyping(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      setTyping(false);
      commit(value.trim());
    }, delayMs);
  };
  return { text, onSearch };
}
