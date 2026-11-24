import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useLedger, useSuppliers } from '../../api/hooks/ledgers';
import type { SupplierOut } from '../../api/ledgerTypes';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { Money } from '../../components/Money';
import { PageHeader } from '../../components/PageHeader';
import { Table, type Column } from '../../components/Table';
import { useToast } from '../../components/Toast';
import { submitErrorMessage } from '../../lib/idempotency';

export default function SuppliersList() {
  const [q, setQ] = useState('');
  const [inactive, setInactive] = useState(false);
  const [adding, setAdding] = useState(false);
  const list = useSuppliers(q.trim(), inactive);
  const rows = list.data?.items ?? [];

  const columns: Column<SupplierOut>[] = [
    {
      key: 'name',
      header: 'Supplier',
      render: (x) => (
        <Link to={`/suppliers/${x.id}`}>
          {x.name}
          {x.active ? '' : ' (inactive)'}
        </Link>
      ),
    },
    { key: 'place', header: 'Place', render: (x) => x.place ?? '' },
    { key: 'owed', header: 'We owe', numeric: true, render: (x) => <Money paise={x.outstanding_paise} /> },
    {
      key: 'overdue',
      header: 'Overdue',
      numeric: true,
      render: (x) =>
        (x.overdue_paise ?? 0) > 0 ? (
          <strong>
            <Money paise={x.overdue_paise} />
          </strong>
        ) : (
          <Money paise={0} />
        ),
    },
    {
      key: 'adv',
      header: 'Advance held',
      numeric: true,
      render: (x) => <Money paise={x.advance_remaining_paise} />,
    },
  ];

  return (
    <>
      <PageHeader
        title="Suppliers"
        subtitle="Bills we owe, payments made, and advances paid before a bill."
        actions={
          <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>
            Add supplier
          </button>
        }
      />
      <div className="stack">
        <section className="card filters" aria-label="Filters">
          <div className="row">
            <label htmlFor="sup-q" className="sr-only">
              Search suppliers
            </label>
            <input
              id="sup-q"
              className="control"
              type="search"
              placeholder="Search by name"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
            <label className="check">
              <input type="checkbox" checked={inactive} onChange={(e) => setInactive(e.target.checked)} />
              Include inactive
            </label>
          </div>
        </section>
        {list.isError && !list.data ? (
          <ErrorState
            error={list.error}
            title="Could not load the suppliers"
            onRetry={() => void list.refetch()}
          />
        ) : !list.isPending && rows.length === 0 ? (
          <EmptyState title="No suppliers yet">
            Add a supplier, then record its bills and payments.
          </EmptyState>
        ) : (
          <Table
            caption="Suppliers"
            columns={columns}
            rows={rows}
            rowKey={(x) => x.id}
            loading={list.isPending}
          />
        )}
      </div>
      {adding ? <AddSupplierDialog onClose={() => setAdding(false)} /> : null}
    </>
  );
}

function AddSupplierDialog({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const navigate = useNavigate();
  const ledger = useLedger<SupplierOut>();
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [place, setPlace] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (name.trim() === '') return;
    ledger.mutate(
      {
        path: '/suppliers',
        body: { name: name.trim(), phone: phone.trim() || null, place: place.trim() || null },
      },
      {
        onSuccess: (s) => {
          toast.success('Supplier added');
          onClose();
          navigate(`/suppliers/${(s as SupplierOut).id}`);
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title="Add supplier"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="supplier-form" className="btn btn-primary" disabled={ledger.isPending}>
            {ledger.isPending ? 'Saving...' : 'Add supplier'}
          </button>
        </>
      }
    >
      <form id="supplier-form" className="stack" onSubmit={submit} noValidate>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <FormField
          label="Name"
          required
          error={submitted && name.trim() === '' ? "Enter the supplier's name" : undefined}
        >
          {(p) => (
            <input
              {...p}
              className="control"
              maxLength={120}
              value={name}
              onChange={(e) => setName(e.target.value)}
              data-autofocus
            />
          )}
        </FormField>
        <div className="grid-2">
          <FormField label="Phone (optional)">
            {(p) => (
              <input
                {...p}
                className="control"
                maxLength={32}
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="Place (optional)">
            {(p) => (
              <input
                {...p}
                className="control"
                maxLength={80}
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
