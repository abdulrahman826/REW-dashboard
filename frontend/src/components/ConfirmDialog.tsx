import { useState, type ReactNode } from 'react';
import { FormField } from './FormField';
import { Modal } from './Modal';

interface Props {
  open: boolean;
  title: string;
  children: ReactNode;
  confirmLabel?: string;
  /** destructive action: red confirm button */
  danger?: boolean;
  busy?: boolean;
  /** when set, a required reason box is shown and passed to onConfirm */
  reasonLabel?: string;
  onConfirm: (reason: string) => void;
  onCancel: () => void;
}

function ConfirmBody({
  title,
  children,
  confirmLabel = 'Confirm',
  danger,
  busy,
  reasonLabel,
  onConfirm,
  onCancel,
}: Omit<Props, 'open'>) {
  const [reason, setReason] = useState('');
  const missingReason = reasonLabel !== undefined && reason.trim() === '';
  return (
    <Modal
      open
      title={title}
      onClose={onCancel}
      footer={
        <>
          <button type="button" className="btn" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
          <button
            type="button"
            className={`btn ${danger ? 'btn-danger' : 'btn-primary'}`}
            disabled={busy || missingReason}
            onClick={() => onConfirm(reason.trim())}
          >
            {confirmLabel}
          </button>
        </>
      }
    >
      <div>{children}</div>
      {reasonLabel !== undefined ? (
        <FormField label={reasonLabel} required>
          {(p) => (
            <textarea
              {...p}
              className="control"
              rows={3}
              maxLength={500}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          )}
        </FormField>
      ) : null}
    </Modal>
  );
}

/** Mounts its body only while open, so the reason box starts empty every time. */
export function ConfirmDialog({ open, ...rest }: Props) {
  return open ? <ConfirmBody {...rest} /> : null;
}
