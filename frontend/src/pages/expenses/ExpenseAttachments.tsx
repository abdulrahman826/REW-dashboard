import { useRef, useState } from 'react';
import { useExpenseAttachments, useLedger } from '../../api/hooks/ledgers';
import { useAuth } from '../../auth/AuthContext';
import { errorMessage } from '../../components/ErrorState';
import { useToast } from '../../components/Toast';
import { formatBytes } from '../../lib/format';
import { useIdempotencyKey } from '../../lib/idempotency';
import { VoidDialog, useVoidTarget } from '../ledgerUi';

const MAX_BYTES = 3 * 1024 * 1024;
const TYPES = ['application/pdf', 'image/jpeg', 'image/png'];

function toBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('The file could not be read'));
    reader.onload = () => resolve(String(reader.result).replace(/^data:[^,]*,/, ''));
    reader.readAsDataURL(file);
  });
}

/** Receipts of one expense: any user may add (PDF, JPEG or PNG, at most 3 MB); only the owner removes. */
export function ExpenseAttachments({ expenseId, locked }: { expenseId: number; locked: boolean }) {
  const { isOwner } = useAuth();
  const toast = useToast();
  const list = useExpenseAttachments(expenseId);
  const ledger = useLedger();
  const idem = useIdempotencyKey();
  const input = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [removeTarget, setRemoveTarget] = useVoidTarget();

  const pick = async (file: File | undefined) => {
    setProblem(null);
    if (!file) return;
    if (file.size === 0) return setProblem('The file is empty.');
    if (!TYPES.includes(file.type)) return setProblem('Only PDF, JPEG and PNG files can be attached.');
    if (file.size > MAX_BYTES) return setProblem('The file is larger than 3 MB.');
    try {
      const body = { filename: file.name, data_base64: await toBase64(file) };
      ledger.mutate(
        { path: `/expenses/${expenseId}/attachments`, body, idempotencyKey: idem.keyFor(body) },
        {
          onSuccess: () => {
            idem.reset();
            toast.success('Receipt attached');
          },
          onError: (e) => setProblem(errorMessage(e)),
        },
      );
    } catch (e) {
      setProblem(errorMessage(e));
    }
    if (input.current) input.current.value = '';
  };

  const items = list.data?.items ?? [];
  return (
    <section aria-label="Receipts">
      <h3 className="section-title">Receipts</h3>
      {items.length === 0 ? (
        <p className="muted">No receipt attached.</p>
      ) : (
        <ul className="plain">
          {items.map((a) => (
            <li key={a.id}>
              <a href={`/api/attachments/${a.id}/download`} download>
                {a.filename}
              </a>{' '}
              <span className="muted">
                {formatBytes(a.size_bytes)} · {a.added_by}
              </span>{' '}
              {isOwner ? (
                <button
                  type="button"
                  className="btn btn-quiet"
                  onClick={() =>
                    setRemoveTarget({
                      path: `/attachments/${a.id}/void`,
                      question: <>Remove {a.filename}?</>,
                    })
                  }
                  aria-label={`Remove ${a.filename}`}
                >
                  Remove
                </button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      {!locked ? (
        <div className="row">
          <label htmlFor="receipt-file" className="sr-only">
            Attach a receipt
          </label>
          <input
            id="receipt-file"
            ref={input}
            type="file"
            accept="application/pdf,image/jpeg,image/png"
            disabled={ledger.isPending}
            onChange={(e) => void pick(e.target.files?.[0])}
          />
        </div>
      ) : null}
      {problem ? (
        <p className="field-error" role="alert">
          {problem}
        </p>
      ) : null}
      <VoidDialog
        target={removeTarget}
        title="Remove receipt"
        confirmLabel="Remove"
        onClose={() => setRemoveTarget(null)}
      />
    </section>
  );
}
