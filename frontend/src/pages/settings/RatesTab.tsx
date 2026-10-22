import { useState, type FormEvent } from 'react';
import { ApiError } from '../../api/client';
import { useUpdateSettings } from '../../api/hooks/admin';
import type { Settings } from '../../api/types';
import { Badge } from '../../components/Badge';
import { errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { NumberField } from '../../components/NumberField';
import { useToast } from '../../components/Toast';
import { ratesFormOf, ratesRequest, type RatesField } from './settingsModel';

const SERVER_FIELDS: Record<string, RatesField> = {
  density: 'density',
  default_sheet_cost_per_kg: 'sheet',
  default_scrap_per_kg: 'scrap',
};

export function RatesTab({ settings }: { settings: Settings }) {
  const toast = useToast();
  const update = useUpdateSettings();
  const [form, setForm] = useState(() => ratesFormOf(settings));
  const [submitted, setSubmitted] = useState(false);
  const [serverErrors, setServerErrors] = useState<Partial<Record<RatesField, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);

  const { errors, body } = ratesRequest(settings, form);
  const changed = Object.keys(body).length > 0 || Object.keys(errors).length > 0; // an invalid edit can still be submitted to see why
  const error = (k: RatesField) => serverErrors[k] ?? (submitted ? errors[k] : undefined);
  const set = (k: RatesField) => (v: string) => setForm((f) => ({ ...f, [k]: v }));
  const sheetUnset = settings.default_sheet_cost_per_kg === null;
  const scrapUnset = settings.default_scrap_per_kg === null;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    setServerErrors({});
    if (Object.keys(errors).length > 0 || Object.keys(body).length === 0) return;
    update.mutate(body, {
      onSuccess: () => {
        setSubmitted(false);
        toast.success('Rates and density saved');
      },
      onError: (err) => {
        const mapped: Partial<Record<RatesField, string>> = {};
        if (err instanceof ApiError && err.fieldErrors) {
          for (const [field, message] of Object.entries(err.fieldErrors)) {
            const key = SERVER_FIELDS[field];
            if (key) mapped[key] = message;
          }
        }
        setServerErrors(mapped);
        setFormError(errorMessage(err));
      },
    });
  };

  return (
    <form className="card stack" onSubmit={submit} noValidate aria-label="Rates and density">
      <h2 className="section-title">Rates &amp; density</h2>
      <div className="banner banner-info">
        <span>
          Assistants never see or type the sheet cost or the scrap rate. Every order and estimate an assistant
          creates uses the <strong>default rates</strong> below and is marked DEFAULT RATES for you to review.
          Until both defaults are set, assistants cannot save orders or estimates.
        </span>
      </div>
      {sheetUnset || scrapUnset ? (
        <div className="banner banner-warn" role="alert">
          <Badge tone="warn">NOT SET</Badge>
          <span>
            {sheetUnset ? 'Default sheet cost is not set. ' : ''}
            {scrapUnset ? 'Default scrap rate is not set. ' : ''}
            Assistants will get an error when they save an order or estimate.
          </span>
        </div>
      ) : null}
      {formError ? (
        <div className="banner banner-danger" role="alert">
          {formError}
        </div>
      ) : null}
      <div className="filter-grid">
        <FormField
          label="Steel density (g/cm3)"
          required
          hint="Turns sheet size and thickness into weight."
          error={error('density')}
        >
          {(p) => <NumberField {...p} value={form.density} onChange={set('density')} decimals={4} />}
        </FormField>
        <FormField
          label="Default sheet cost (Rs per kg)"
          hint={sheetUnset ? 'Not set' : undefined}
          error={error('sheet')}
        >
          {(p) => <NumberField {...p} value={form.sheet} onChange={set('sheet')} decimals={4} />}
        </FormField>
        <FormField
          label="Default scrap rate (Rs per kg)"
          hint={scrapUnset ? 'Not set' : undefined}
          error={error('scrap')}
        >
          {(p) => <NumberField {...p} value={form.scrap} onChange={set('scrap')} decimals={4} />}
        </FormField>
      </div>
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={update.isPending || !changed}>
          {update.isPending ? 'Saving...' : 'Save rates & density'}
        </button>
        {!changed ? <span className="muted">No changes to save</span> : null}
      </div>
    </form>
  );
}
