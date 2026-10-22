import { useCallback, useContext, useEffect, useRef, type MutableRefObject } from 'react';
import { UNSAFE_DataRouterContext, useBlocker, useNavigate } from 'react-router-dom';
import { ConfirmDialog } from './ConfirmDialog';

/** `leaveTo(path)` navigates without the unsaved-changes prompt: use it after saving or after the user chose to discard. */
export function useLeaveNavigation() {
  const navigate = useNavigate();
  const bypass = useRef(false);
  const leaveTo = useCallback(
    (path: string) => {
      bypass.current = true;
      navigate(path);
    },
    [navigate],
  );
  return { bypass, leaveTo };
}

/** Mounted only while there are unsaved changes. */
function RouteLeavePrompt({ bypass }: { bypass: MutableRefObject<boolean> }) {
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      !bypass.current && currentLocation.pathname !== nextLocation.pathname,
  );
  return (
    <ConfirmDialog
      open={blocker.state === 'blocked'}
      title="Leave without saving?"
      confirmLabel="Leave and discard"
      danger
      onConfirm={() => blocker.proceed?.()}
      onCancel={() => blocker.reset?.()}
    >
      <p>You have changes that are not saved. If you leave this page they will be lost.</p>
    </ConfirmDialog>
  );
}

/**
 * Protects a form with unsaved changes: the browser's own prompt on reload / tab close, and (under a data router,
 * which is what the app uses) a dialog when leaving through a link, the menu or the back button.
 */
export function UnsavedGuard({ dirty, bypass }: { dirty: boolean; bypass: MutableRefObject<boolean> }) {
  const inDataRouter = useContext(UNSAFE_DataRouterContext) !== null;
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  return inDataRouter && dirty ? <RouteLeavePrompt bypass={bypass} /> : null;
}
