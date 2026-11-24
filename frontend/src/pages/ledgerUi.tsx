import { useState, type ReactNode } from 'react';
import { useLedger } from '../api/hooks/ledgers';
import { Badge, type Tone } from '../components/Badge';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { errorMessage } from '../components/ErrorState';
import { useToast } from '../components/Toast';

const TONES: Record<string, Tone> = {
  paid: 'ok',
  part: 'warn',
  unpaid: 'neutral',
  overdue: 'danger',
  void: 'danger',
  open: 'info',
  closed: 'neutral',
};
const LABELS: Record<string, string> = {
  paid: 'PAID',
  part: 'PART PAID',
  unpaid: 'UNPAID',
  overdue: 'OVERDUE',
  void: 'VOIDED',
  open: 'OPEN',
  closed: 'CLOSED',
};

/** Payment / period status chip: always text, never colour alone. */
export function StatusBadge({ status }: { status: string }) {
  return <Badge tone={TONES[status] ?? 'neutral'}>{LABELS[status] ?? status.toUpperCase()}</Badge>;
}

/** A struck-through span for a voided row. */
export function Struck({ voided, children }: { voided: boolean; children: ReactNode }) {
  return <span className={voided ? 'struck' : undefined}>{children}</span>;
}

interface VoidTarget {
  /** POST path of the void route */
  path: string;
  /** what the dialog says, e.g. "Void this payment of ₹500?" */
  question: ReactNode;
}

/**
 * The owner's void flow for any ledger row: a reason is required, the row stays (struck through) and the figures
 * recompute. `onDone` runs after the server accepted it.
 */
export function VoidDialog({
  target,
  title = 'Void',
  confirmLabel = 'Void',
  onClose,
}: {
  target: VoidTarget | null;
  title?: string;
  confirmLabel?: string;
  onClose: () => void;
}) {
  const toast = useToast();
  const ledger = useLedger();
  return (
    <ConfirmDialog
      open={target !== null}
      danger
      title={title}
      confirmLabel={confirmLabel}
      reasonLabel="Reason for voiding"
      busy={ledger.isPending}
      onCancel={onClose}
      onConfirm={(reason) => {
        if (!target) return;
        ledger.mutate(
          { path: target.path, body: { reason } },
          {
            onSuccess: () => {
              toast.success('Voided');
              onClose();
            },
            onError: (e) => toast.error(errorMessage(e)),
          },
        );
      }}
    >
      {target ? <p>{target.question} It stays in the list marked VOIDED and the figures recompute.</p> : null}
    </ConfirmDialog>
  );
}

/** Owner-visible void state for a row the page keeps in React state. */
export function useVoidTarget() {
  return useState<VoidTarget | null>(null);
}

/**
 * Removing something that was entered by mistake (an estimate, an unused customer, a salary month generated in error):
 * a reason is required and the page goes on to `onDone`. The server says why when it is not allowed.
 */
export function RemoveDialog({
  open,
  path,
  title,
  confirmLabel,
  children,
  onClose,
  onDone,
}: {
  open: boolean;
  path: string;
  title: string;
  confirmLabel: string;
  children: ReactNode;
  onClose: () => void;
  onDone: () => void;
}) {
  const toast = useToast();
  const ledger = useLedger();
  return (
    <ConfirmDialog
      open={open}
      danger
      title={title}
      confirmLabel={confirmLabel}
      reasonLabel="Why is it being removed"
      busy={ledger.isPending}
      onCancel={onClose}
      onConfirm={(reason) => {
        // a promise, not mutate() callbacks: the page behind the dialog may disappear as soon as the data is gone
        ledger
          .mutateAsync({ path, body: { reason } })
          .then(() => {
            toast.success('Removed');
            onClose();
            onDone();
          })
          .catch((e: unknown) => toast.error(errorMessage(e)));
      }}
    >
      {children}
    </ConfirmDialog>
  );
}
