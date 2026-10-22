import { useState, type FormEvent } from 'react';
import { ApiError } from '../../api/client';
import { useUpdateSettings } from '../../api/hooks/admin';
import type { Business, Settings } from '../../api/types';
import { errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { useToast } from '../../components/Toast';
import { businessChanges, validateBusiness, type BusinessField } from './settingsModel';

const LABELS: Record<BusinessField, string> = {
  name: 'Business name',
  address: 'Address',
  phone: 'Phone',
  quote_footer: 'Quotation footer',
};

export function BusinessTab({ settings }: { settings: Settings }) {
  const toast = useToast();
  const update = useUpdateSettings();
  const [form, setForm] = useState<Business>(settings.business);
  const [submitted, setSubmitted] = useState(false);
  const [serverErrors, setServerErrors] = useState<Partial<Record<BusinessField, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);

  const problems = validateBusiness(form);
  const changes = businessChanges(settings.business, form);
  const changed = Object.keys(changes).length > 0;
  const error = (k: BusinessField) => serverErrors[k] ?? (submitted ? problems[k] : undefined);
  const set = (k: BusinessField, v: string) => setForm((f) => ({ ...f, [k]: v }));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    setServerErrors({});
    if (Object.keys(problems).length > 0 || !changed) return;
    update.mutate(
      { business: changes },
      {
        onSuccess: () => {
          setSubmitted(false);
          toast.success('Business details saved');
        },
        onError: (err) => {
          const mapped: Partial<Record<BusinessField, string>> = {};
          if (err instanceof ApiError && err.fieldErrors) {
            for (const k of Object.keys(LABELS) as BusinessField[]) {
              const m = err.fieldErrors[k];
              if (m) mapped[k] = m;
            }
          }
          setServerErrors(mapped);
          setFormError(errorMessage(err));
        },
      },
    );
  };

  return (
    <form className="card stack" onSubmit={submit} noValidate aria-label="Business details">
      <h2 className="section-title">Business details</h2>
      <p className="muted">Shown on quotations and printouts.</p>
      {formError ? (
        <div className="banner banner-danger" role="alert">
          {formError}
        </div>
      ) : null}
      <FormField label={LABELS.name} error={error('name')}>
        {(p) => (
          <input {...p} className="control" value={form.name} onChange={(e) => set('name', e.target.value)} />
        )}
      </FormField>
      <FormField label={LABELS.address} error={error('address')}>
        {(p) => (
          <textarea
            {...p}
            className="control"
            rows={2}
            value={form.address}
            onChange={(e) => set('address', e.target.value)}
          />
        )}
      </FormField>
      <FormField label={LABELS.phone} error={error('phone')}>
        {(p) => (
          <input
            {...p}
            className="control"
            inputMode="tel"
            value={form.phone}
            onChange={(e) => set('phone', e.target.value)}
          />
        )}
      </FormField>
      <FormField
        label={LABELS.quote_footer}
        hint="A line printed at the bottom of every quotation, e.g. validity or payment terms."
        error={error('quote_footer')}
      >
        {(p) => (
          <textarea
            {...p}
            className="control"
            rows={3}
            value={form.quote_footer}
            onChange={(e) => set('quote_footer', e.target.value)}
          />
        )}
      </FormField>
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={update.isPending || !changed}>
          {update.isPending ? 'Saving...' : 'Save business details'}
        </button>
        {!changed ? <span className="muted">No changes to save</span> : null}
      </div>
    </form>
  );
}
