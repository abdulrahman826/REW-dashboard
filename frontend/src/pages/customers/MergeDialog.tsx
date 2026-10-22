import { useState, type FormEvent } from 'react';
import { useCustomers, useMergeCustomer } from '../../api/hooks/customers';
import type { CustomerListItem, MergeResult } from '../../api/types';
import { CustomerPicker } from '../../components/CustomerPicker';
import { errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { Money } from '../../components/Money';
import { customerKey } from './customerModel';

interface Props {
  open: boolean;
  /** the customer that will disappear */
  source: { id: number; name: string };
  /** a name to look up and preselect as the customer to keep (the duplicate-name conflict passes it) */
  keepName?: string;
  onClose: () => void;
  onMerged: (result: MergeResult, keep: { id: number; name: string }) => void;
}

export function MergeDialog({ open, ...rest }: Props) {
  return open ? <MergeBody {...rest} /> : null;
}

function Summary({ title, customer }: { title: string; customer: CustomerListItem | null | undefined }) {
  return (
    <section className="card" aria-label={title}>
      <h3 className="section-title">{title}</h3>
      {customer ? (
        <dl className="details">
          <dt>Name</dt>
          <dd>{customer.name}</dd>
          <dt>Orders</dt>
          <dd>
            {customer.orders} ({customer.open_orders} open)
          </dd>
          <dt>Outstanding</dt>
          <dd>
            <Money paise={customer.outstanding_paise} />
          </dd>
          <dt>Credit</dt>
          <dd>
            <Money paise={customer.credit_paise} />
          </dd>
        </dl>
      ) : (
        <p className="muted">Loading...</p>
      )}
    </section>
  );
}

function MergeBody({ source, keepName, onClose, onMerged }: Omit<Props, 'open'>) {
  const merge = useMergeCustomer(source.id);
  const [text, setText] = useState(keepName ?? '');
  const [picked, setPicked] = useState<CustomerListItem | null>(null);
  const [edited, setEdited] = useState(false);
  const [typed, setTyped] = useState('');
  const [error, setError] = useState<string | null>(null);

  // both customers' counts and balances come from the API, never from this screen's own sums
  const sourceLookup = useCustomers({ q: source.name, limit: 100 });
  const sourceSummary = sourceLookup.data?.items.find((c) => c.id === source.id);
  const keepLookup = useCustomers({ q: keepName, limit: 100 }, Boolean(keepName));
  const preselected = keepName
    ? keepLookup.data?.items.find((c) => customerKey(c.name) === customerKey(keepName) && c.id !== source.id)
    : undefined;
  const keep = picked ?? (edited ? null : (preselected ?? null));
  const same = keep !== null && keep.id === source.id;
  const confirmed = keep !== null && customerKey(typed) === customerKey(keep.name);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!keep || same || !confirmed || merge.isPending) return;
    setError(null);
    merge.mutate(keep.id, {
      onSuccess: (r) => onMerged(r, { id: keep.id, name: keep.name }),
      onError: (err) => setError(errorMessage(err)),
    });
  };

  return (
    <Modal
      open
      wide
      title={`Merge ${source.name}`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={merge.isPending}>
            Cancel
          </button>
          <button
            type="submit"
            form="merge-form"
            className="btn btn-danger"
            disabled={!keep || same || !confirmed || merge.isPending}
          >
            {merge.isPending ? 'Merging...' : 'Merge customers'}
          </button>
        </>
      }
    >
      <form id="merge-form" className="stack" onSubmit={submit} noValidate>
        {error ? (
          <div className="banner banner-danger" role="alert">
            {error}
          </div>
        ) : null}
        <FormField
          label="Customer to keep"
          hint={`Everything of ${source.name} moves onto the customer you pick.`}
          error={same ? 'Pick a different customer' : undefined}
        >
          {(p) => (
            <CustomerPicker
              {...p}
              existingOnly
              value={text}
              onChange={(name) => {
                setText(name);
                setEdited(true);
                setPicked((k) => (k && customerKey(k.name) === customerKey(name) ? k : null));
              }}
              onSelect={setPicked}
              autoFocus
            />
          )}
        </FormField>
        <div className="grid-2">
          <Summary title="Will disappear" customer={sourceSummary} />
          <Summary title="Will be kept" customer={keep && !same ? keep : null} />
        </div>
        <ul className="muted">
          <li>
            All orders, payments and estimates of {source.name} move to{' '}
            {keep && !same ? keep.name : 'the kept customer'}.
          </li>
          <li>
            Orders and payments of both customers are combined on the kept customer. Credit stays credit and
            is not applied automatically.
          </li>
          <li>{source.name} no longer appears in the customer list.</li>
          <li>
            <strong>This cannot be undone from the screen.</strong>
          </li>
        </ul>
        {keep && !same ? (
          <FormField label={`Type the name of the customer to keep (${keep.name}) to confirm`} required>
            {(p) => (
              <input
                {...p}
                className="control"
                type="text"
                autoComplete="off"
                value={typed}
                onChange={(e) => setTyped(e.target.value)}
              />
            )}
          </FormField>
        ) : null}
      </form>
    </Modal>
  );
}
