import { useApplyCredit } from '../../api/hooks/customers';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { errorMessage } from '../../components/ErrorState';
import { useToast } from '../../components/Toast';
import { formatRupees } from '../../lib/format';

export interface CreditCustomer {
  id: number;
  name: string;
  credit_paise: number;
  outstanding_paise: number;
}

/** The Apply credit button is offered only when there is credit to move and something to move it onto. */
export function canApplyCredit(c: Pick<CreditCustomer, 'credit_paise' | 'outstanding_paise'>): boolean {
  return c.credit_paise > 0 && c.outstanding_paise > 0;
}

/**
 * D-3: credit is only ever applied on a person's explicit action. The amount moved is the smaller of the
 * credit and what is outstanding (a comparison of two API figures, not a calculation); the API reports what it applied.
 */
export function ApplyCreditDialog({
  customer,
  onClose,
}: {
  customer: CreditCustomer | null;
  onClose: () => void;
}) {
  const toast = useToast();
  const apply = useApplyCredit();
  const moved = customer ? Math.min(customer.credit_paise, customer.outstanding_paise) : 0;
  return (
    <ConfirmDialog
      open={customer !== null}
      title="Apply credit"
      confirmLabel="Apply credit"
      busy={apply.isPending}
      onCancel={onClose}
      onConfirm={() => {
        if (!customer) return;
        apply.mutate(customer.id, {
          onSuccess: (r) => {
            toast.success(`Applied ${formatRupees(r.applied_paise, 'paise')} of credit`);
            onClose();
          },
          onError: (e) => toast.error(errorMessage(e)),
        });
      }}
    >
      {customer ? (
        <div className="stack-tight">
          <p>
            Move <strong>{formatRupees(moved, 'paise')}</strong> of credit onto this customer&apos;s oldest
            open orders. Total collected does not change.
          </p>
          <p className="muted">
            {customer.name} has {formatRupees(customer.credit_paise, 'paise')} credit and{' '}
            {formatRupees(customer.outstanding_paise, 'paise')} outstanding.
            {customer.credit_paise > customer.outstanding_paise
              ? ' Credit beyond what is outstanding stays as credit.'
              : ''}
          </p>
        </div>
      ) : null}
    </ConfirmDialog>
  );
}
