import { useVoidPayment } from '../../api/hooks/payments';
import type { PaymentOut } from '../../api/types';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { errorMessage } from '../../components/ErrorState';
import { useToast } from '../../components/Toast';
import { formatDate, formatRupees } from '../../lib/format';

/** Owner only (the API enforces it): a reason is required, the payment stays listed as VOIDED (D-5). */
export function VoidPaymentDialog({ payment, onClose }: { payment: PaymentOut | null; onClose: () => void }) {
  const toast = useToast();
  const voidPayment = useVoidPayment();
  return (
    <ConfirmDialog
      open={payment !== null}
      danger
      title="Void payment"
      confirmLabel="Void payment"
      reasonLabel="Reason for voiding"
      busy={voidPayment.isPending}
      onCancel={onClose}
      onConfirm={(reason) => {
        if (!payment) return;
        voidPayment.mutate(
          { id: payment.id, reason },
          {
            onSuccess: () => {
              toast.success('Payment voided');
              onClose();
            },
            onError: (e) => toast.error(errorMessage(e)),
          },
        );
      }}
    >
      {payment ? (
        <p>
          Void the payment of <strong>{formatRupees(payment.amount_paise, 'paise')}</strong> dated{' '}
          {formatDate(payment.paid_on)}? It no longer counts in any total and stays in the list marked VOIDED.
        </p>
      ) : null}
    </ConfirmDialog>
  );
}
