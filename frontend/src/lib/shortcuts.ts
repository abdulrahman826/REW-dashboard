import { useEffect } from 'react';

/** true when a key press belongs to a text control or an open dialog, so a one-key shortcut must not fire. */
export function shouldIgnoreShortcut(e: KeyboardEvent): boolean {
  if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return true;
  const t = e.target;
  if (t instanceof HTMLElement) {
    if (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return true;
  }
  return document.querySelector('[role="dialog"]') !== null;
}

export interface Shortcuts {
  help: () => void;
  newOrder: () => void;
  focusSearch: () => void;
}

/** `?` help, `n` new order, `/` search box. Never fires while typing in a field or when a dialog is open. */
export function useShortcuts({ help, newOrder, focusSearch }: Shortcuts): void {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (shouldIgnoreShortcut(e)) return;
      if (e.key === '?') help();
      else if (e.key === 'n') newOrder();
      else if (e.key === '/') {
        e.preventDefault(); // otherwise the slash would be typed into the box we just focused
        focusSearch();
      } else return;
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [help, newOrder, focusSearch]);
}

export const SHORTCUT_LIST: { keys: string; does: string }[] = [
  { keys: '/', does: 'Jump to the search box on this page' },
  { keys: 'n', does: 'Start a new order' },
  { keys: '?', does: 'Show this list' },
  { keys: 'Esc', does: 'Close a dialog' },
  { keys: 'Tab / Shift+Tab', does: 'Move between fields' },
  { keys: 'Enter', does: 'Save the order or estimate form' },
];
