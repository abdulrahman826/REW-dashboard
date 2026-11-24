import { useState } from 'react';
import { useJobMaterial } from '../../api/hooks/ledgers';
import { useAuth } from '../../auth/AuthContext';
import { Badge } from '../../components/Badge';
import { Money } from '../../components/Money';
import { formatKg } from '../../lib/format';
import { CloseoutDialog, IssueDialog } from './MaterialDialogs';

interface Props {
  jobId: number;
  lifecycle: string;
  finishedKg: number | null;
}

/** Sheets issued to this order, shortage warnings and the material closeout. Cost shows to the owner only. */
export function MaterialCard({ jobId, lifecycle, finishedKg }: Props) {
  const { isOwner } = useAuth();
  const query = useJobMaterial(jobId);
  const [dialog, setDialog] = useState<'issue' | 'damage' | 'closeout' | null>(null);
  const m = query.data;
  if (!m) return null;
  const co = m.closeout;
  const canIssue = (lifecycle === 'pending' || lifecycle === 'in_progress') && !co;
  const canClose =
    ['in_progress', 'completed', 'cancelled'].includes(lifecycle) && !co && m.issued.length > 0;
  return (
    <section className="card no-print stack" aria-label="Material">
      <h2>Material</h2>
      {m.open_shortage_qty > 0 ? (
        <div className="banner banner-warn" role="status">
          {m.open_shortage_qty} sheet(s) were issued beyond the recorded stock. The owner reviews this; the
          cost of this order stays provisional until then.
        </div>
      ) : null}
      {m.issued.length === 0 ? (
        <p className="muted">No material issued to this order yet.</p>
      ) : (
        <ul className="plain">
          {m.issued.map((x) => (
            <li key={x.item_id}>
              {x.qty} x {x.item}
            </li>
          ))}
        </ul>
      )}
      {isOwner && m.issued_cost_paise != null ? (
        <p>
          Cost of material issued: <Money paise={m.issued_cost_paise} />
          {m.damage_paise ? (
            <>
              {' '}
              · damage charged: <Money paise={m.damage_paise} />
            </>
          ) : null}
          {m.unpriced_qty ? (
            <>
              {' '}
              · <Badge tone="warn">{m.unpriced_qty} sheet(s) from stock with no cost set</Badge>
            </>
          ) : null}
        </p>
      ) : null}
      {co ? (
        <div className="stack" aria-label="Closeout">
          <p>
            <strong>Closed out</strong>{' '}
            <Badge tone={co.provisional ? 'warn' : 'ok'}>{co.provisional ? 'PROVISIONAL' : 'FINAL'}</Badge>
          </p>
          <p>
            Issued {formatKg(Number(co.issued_weight_kg))} · finished{' '}
            {formatKg(Number(co.finished_weight_kg))} · offcuts {formatKg(Number(co.offcut_weight_kg))} ·
            scrap {formatKg(Number(co.scrap_weight_kg))} · not accounted for{' '}
            {formatKg(Number(co.unaccounted_kg))}
          </p>
          {co.reasons.length > 0 ? (
            <p className="muted">Provisional because: {co.reasons.join('; ')}.</p>
          ) : null}
          {isOwner && co.material_cost_paise != null ? (
            <p>
              Material cost <Money paise={co.material_cost_paise} /> (issued{' '}
              <Money paise={co.issued_cost_paise} /> less offcuts returned{' '}
              <Money paise={co.offcut_value_paise} />)
            </p>
          ) : null}
        </div>
      ) : null}
      <div className="row">
        {canIssue ? (
          <button type="button" className="btn btn-primary" onClick={() => setDialog('issue')}>
            Issue material
          </button>
        ) : null}
        {canIssue || lifecycle === 'in_progress' ? (
          <button type="button" className="btn" onClick={() => setDialog('damage')}>
            Record damage
          </button>
        ) : null}
        {canClose ? (
          <button type="button" className="btn" onClick={() => setDialog('closeout')}>
            Close out material
          </button>
        ) : null}
      </div>
      {dialog === 'issue' || dialog === 'damage' ? (
        <IssueDialog jobId={jobId} mode={dialog} onClose={() => setDialog(null)} />
      ) : null}
      {dialog === 'closeout' ? (
        <CloseoutDialog jobId={jobId} material={m} finishedKg={finishedKg} onClose={() => setDialog(null)} />
      ) : null}
    </section>
  );
}
