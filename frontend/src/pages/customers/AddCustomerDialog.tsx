import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, api } from '../../api/client';
import { useCreateCustomer } from '../../api/hooks/customers';
import type { CustomerListItem, Page } from '../../api/types';
import { errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { useToast } from '../../components/Toast';
import { customerKey, serverContactErrors, validateContact, type ContactErrors } from './customerModel';

interface Props {
  open: boolean;
  onClose: () => void;
  /** called with the new customer's id once saved */
  onCreated: (id: number) => void;
}

export function AddCustomerDialog({ open, ...rest }: Props) {
  return open ? <AddBody {...rest} /> : null;
}

function AddBody({ onClose, onCreated }: Omit<Props, 'open'>) {
  const toast = useToast();
  const create = useCreateCustomer();
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [place, setPlace] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [checking, setChecking] = useState(false);
  const [serverErrors, setServerErrors] = useState<ContactErrors>({});
  const [existing, setExisting] = useState<CustomerListItem | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const problems = validateContact({ name, phone, place });
  const error = (key: keyof ContactErrors) => serverErrors[key] ?? (submitted ? problems[key] : undefined);
  const busy = checking || create.isPending;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    setServerErrors({});
    setExisting(null);
    if (Object.keys(problems).length > 0) return;
    const wanted = name.trim();
    // POST /customers updates the contact of a customer with the same name, so a duplicate is caught here
    // instead of silently overwriting that customer's phone and place.
    setChecking(true);
    try {
      const found = await api.get<Page<CustomerListItem>>('/customers', { q: wanted, limit: 100 });
      const same = found.items.find((c) => customerKey(c.name) === customerKey(wanted));
      if (same) {
        setExisting(same);
        return;
      }
    } catch (err) {
      setFormError(errorMessage(err));
      return;
    } finally {
      setChecking(false);
    }
    create.mutate(
      { name: wanted, phone: phone.trim() || null, place: place.trim() || null },
      {
        onSuccess: (c) => {
          toast.success(`Customer ${c.name} added`);
          onCreated(c.id);
        },
        onError: (err) => {
          setServerErrors(serverContactErrors(err instanceof ApiError ? err.fieldErrors : undefined));
          setFormError(errorMessage(err));
        },
      },
    );
  };

  return (
    <Modal
      open
      title="Add customer"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" form="add-customer-form" className="btn btn-primary" disabled={busy}>
            {busy ? 'Saving...' : 'Add customer'}
          </button>
        </>
      }
    >
      <form id="add-customer-form" className="stack" onSubmit={(e) => void submit(e)} noValidate>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        {existing ? (
          <div className="banner banner-warn" role="alert">
            <span>
              A customer named <strong>{existing.name}</strong> already exists.{' '}
              <Link to={`/customers/${existing.id}`}>Open {existing.name}</Link>
            </span>
          </div>
        ) : null}
        <FormField label="Name" required error={error('name')}>
          {(p) => (
            <input
              {...p}
              className="control"
              type="text"
              maxLength={120}
              autoComplete="off"
              value={name}
              onChange={(e) => setName(e.target.value)}
              data-autofocus
            />
          )}
        </FormField>
        <div className="grid-2">
          <FormField label="Phone" error={error('phone')}>
            {(p) => (
              <input
                {...p}
                className="control"
                type="tel"
                maxLength={32}
                autoComplete="off"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="Place" error={error('place')}>
            {(p) => (
              <input
                {...p}
                className="control"
                type="text"
                maxLength={80}
                autoComplete="off"
                value={place}
                onChange={(e) => setPlace(e.target.value)}
              />
            )}
          </FormField>
        </div>
      </form>
    </Modal>
  );
}
