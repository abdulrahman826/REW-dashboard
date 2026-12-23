import { useRef, useState, type FormEvent } from 'react';
import {
  useInventoryItems,
  useLedger,
  useMaterials,
  useMovements,
  useOpeningStock,
} from '../../api/hooks/ledgers';
import {
  MOVEMENT_LABEL,
  type InventoryItemOut,
  type MovementOut,
  type OpeningLine,
} from '../../api/inventoryTypes';
import { useAuth } from '../../auth/AuthContext';
import { Badge } from '../../components/Badge';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { Money } from '../../components/Money';
import { NumberField, focusUnreadableNumber } from '../../components/NumberField';
import { PageHeader } from '../../components/PageHeader';
import { Pagination } from '../../components/Pagination';
import { Select } from '../../components/Select';
import { Table, type Column } from '../../components/Table';
import { Tabs } from '../../components/Tabs';
import { Tile } from '../../components/Tile';
import { useToast } from '../../components/Toast';
import { todayISO } from '../../lib/dates';
import { formatDate } from '../../lib/format';
import { submitErrorMessage } from '../../lib/idempotency';
import { AddItemDialog, AdjustDialog, CountDialog } from './InventoryDialogs';
import { ReviewTab } from './ReviewTab';

export default function InventoryPage() {
  const { isOwner } = useAuth();
  const [dialog, setDialog] = useState<'item' | 'count' | null>(null);
  return (
    <>
      <PageHeader
        title="Inventory"
        subtitle={
          isOwner
            ? 'Sheets and offcuts on hand, what they cost, and every movement.'
            : 'Sheets and offcuts on hand.'
        }
        actions={
          isOwner ? (
            <>
              <button type="button" className="btn" onClick={() => setDialog('count')}>
                Record a count
              </button>
              <button type="button" className="btn btn-primary" onClick={() => setDialog('item')}>
                Add item
              </button>
            </>
          ) : undefined
        }
      />
      {isOwner ? (
        <Tabs
          label="Inventory"
          tabs={[
            { id: 'stock', label: 'Stock', content: <StockTab /> },
            { id: 'movements', label: 'Movements', content: <MovementsTab /> },
            { id: 'opening', label: 'Opening stock', content: <OpeningTab /> },
            { id: 'review', label: 'Needs review', content: <ReviewTab /> },
            { id: 'materials', label: 'Materials', content: <MaterialsTab /> },
          ]}
        />
      ) : (
        <StockTab />
      )}
      {dialog === 'item' ? <AddItemDialog onClose={() => setDialog(null)} /> : null}
      {dialog === 'count' ? <CountDialog onClose={() => setDialog(null)} /> : null}
    </>
  );
}

function StockTab() {
  const { isOwner } = useAuth();
  const [q, setQ] = useState('');
  const [low, setLow] = useState(false);
  const [adjusting, setAdjusting] = useState<InventoryItemOut | null>(null);
  const list = useInventoryItems({ q: q.trim() || undefined, low_only: low || undefined });
  const columns: Column<InventoryItemOut>[] = [
    { key: 'item', header: 'Item', render: (i) => i.label },
    {
      key: 'qty',
      header: 'On hand',
      numeric: true,
      render: (i) => (
        <span>
          {i.on_hand} {i.low ? <Badge tone="warn">LOW</Badge> : null}
        </span>
      ),
    },
    { key: 'min', header: 'Low-stock level', numeric: true, render: (i) => i.min_stock_qty ?? '' },
    ...(isOwner
      ? ([
          { key: 'value', header: 'Value', numeric: true, render: (i) => <Money paise={i.value_paise} /> },
          {
            key: 'avg',
            header: 'Average cost',
            numeric: true,
            render: (i) =>
              i.average_cost_paise != null ? (
                <Money paise={Math.round(i.average_cost_paise)} />
              ) : (
                <span className="muted">not priced</span>
              ),
          },
          {
            key: 'unpriced',
            header: 'Cost unknown',
            numeric: true,
            render: (i) => (i.unpriced_qty ? i.unpriced_qty : ''),
          },
          {
            key: 'actions',
            header: <span className="sr-only">Actions</span>,
            render: (i) => (
              <button
                type="button"
                className="btn"
                onClick={() => setAdjusting(i)}
                aria-label={`Adjust ${i.label}`}
              >
                Adjust
              </button>
            ),
          },
        ] satisfies Column<InventoryItemOut>[])
      : []),
  ];
  return (
    <div className="stack">
      {isOwner ? (
        <div className="tiles" aria-label="Stock totals">
          <Tile
            label="Stock value"
            value={<Money paise={list.data?.total_value_paise} />}
            note="Priced stock only, at average cost"
            loading={list.isPending}
          />
        </div>
      ) : null}
      <section className="card filters" aria-label="Filters">
        <div className="row">
          <label htmlFor="inv-q" className="sr-only">
            Search items
          </label>
          <input
            id="inv-q"
            className="control"
            type="search"
            placeholder="Search by material or size"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <label className="check">
            <input type="checkbox" checked={low} onChange={(e) => setLow(e.target.checked)} />
            Low stock only
          </label>
        </div>
      </section>
      {list.isError && !list.data ? (
        <ErrorState error={list.error} title="Could not load the stock" onRetry={() => void list.refetch()} />
      ) : !list.isPending && (list.data?.items.length ?? 0) === 0 ? (
        <EmptyState title={low || q ? 'No items match' : 'No stock items yet'}>
          {isOwner && !(low || q) ? 'Add an item, then record the opening stock or a supplier bill.' : null}
        </EmptyState>
      ) : (
        <Table
          caption="Stock"
          columns={columns}
          rows={list.data?.items ?? []}
          rowKey={(i) => i.id}
          loading={list.isPending}
        />
      )}
      {adjusting ? <AdjustDialog item={adjusting} onClose={() => setAdjusting(null)} /> : null}
    </div>
  );
}

const PAGE = 25;
function MovementsTab() {
  const [offset, setOffset] = useState(0);
  const [type, setType] = useState('');
  const list = useMovements({ type: type || undefined, limit: PAGE, offset });
  const columns: Column<MovementOut>[] = [
    { key: 'date', header: 'Date', render: (m) => <span className="nowrap">{formatDate(m.moved_on)}</span> },
    { key: 'item', header: 'Item', render: (m) => m.item },
    { key: 'type', header: 'What', render: (m) => MOVEMENT_LABEL[m.type] ?? m.type },
    { key: 'qty', header: 'Sheets', numeric: true, render: (m) => (m.qty > 0 ? `+${m.qty}` : m.qty) },
    {
      key: 'cost',
      header: 'Cost',
      numeric: true,
      render: (m) =>
        m.total_cost_paise == null ? (
          <span className="muted">not priced</span>
        ) : (
          <Money paise={m.total_cost_paise} />
        ),
    },
    { key: 'reason', header: 'Reason', render: (m) => <span className="cell-wide">{m.reason ?? ''}</span> },
    { key: 'by', header: 'By', render: (m) => m.created_by },
  ];
  return (
    <div className="stack">
      <section className="card filters" aria-label="Filters">
        <div className="field">
          <label htmlFor="mv-type">Type</label>
          <Select
            id="mv-type"
            value={type}
            onChange={(v) => {
              setType(v);
              setOffset(0);
            }}
            placeholder="All"
            options={Object.entries(MOVEMENT_LABEL).map(([value, label]) => ({ value, label }))}
          />
        </div>
      </section>
      <Table
        caption="Stock movements"
        columns={columns}
        rows={list.data?.items ?? []}
        rowKey={(m) => m.id}
        loading={list.isPending}
        emptyMessage="No movements yet."
      />
      {!list.isPending ? (
        <Pagination total={list.data?.total ?? 0} limit={PAGE} offset={offset} onChange={setOffset} />
      ) : null}
    </div>
  );
}

interface Row {
  item_id: string;
  qty: string;
  cost: string;
}
function OpeningTab() {
  const toast = useToast();
  const query = useOpeningStock();
  const items = useInventoryItems({ include_inactive: false });
  const ledger = useLedger();
  const [rows, setRows] = useState<Row[] | null>(null);
  const [confirming, setConfirming] = useState(false);
  const section = useRef<HTMLElement>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const sessions = query.data?.items ?? [];
  const draft = sessions.find((x) => x.status === 'draft');
  const final = sessions.find((x) => x.status === 'finalized');
  const act = (path: string, method: 'post' | 'put', body: unknown, done: string, after?: () => void) => {
    setFormError(null);
    ledger.mutate(
      { path, body, method },
      {
        onSuccess: () => {
          toast.success(done);
          after?.();
        },
        onError: (e) => setFormError(submitErrorMessage(e)),
      },
    );
  };
  if (query.isPending) return null;
  if (query.isError)
    return (
      <ErrorState
        error={query.error}
        title="Could not load the opening stock"
        onRetry={() => void query.refetch()}
      />
    );

  if (final) {
    return (
      <section className="card stack" aria-label="Opening stock">
        <h2 className="section-title">Opening stock finalized</h2>
        <p className="muted">
          Counted on {formatDate(final.count_date)}. It can no longer be edited: record later corrections as
          an adjustment or a count.
        </p>
        <ul className="plain">
          {final.lines.map((l: OpeningLine) => (
            <li key={l.item_id}>
              {l.item}: {l.qty}{' '}
              {l.priced ? (
                <>
                  at <Money paise={l.unit_cost_paise} />
                </>
              ) : (
                <Badge tone="warn">COST NOT SET</Badge>
              )}
            </li>
          ))}
        </ul>
      </section>
    );
  }
  if (!draft) {
    return (
      <section className="card stack" aria-label="Opening stock">
        <h2 className="section-title">Opening stock</h2>
        <p>Record what is on the shelves on the day you start using the system. It can be finalized once.</p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <div className="row">
          <button
            type="button"
            className="btn btn-primary"
            disabled={ledger.isPending}
            onClick={() => act('/inventory/opening', 'post', { count_date: todayISO() }, 'Draft started')}
          >
            Start opening stock
          </button>
        </div>
      </section>
    );
  }
  const current: Row[] =
    rows ??
    draft.lines.map((l) => ({
      item_id: String(l.item_id),
      qty: String(l.qty),
      cost: l.unit_cost_paise != null ? String(l.unit_cost_paise / 100) : '',
    }));
  const valid = current.filter((r) => r.item_id && r.qty !== '' && Number(r.qty) >= 1);
  const body = {
    lines: valid.map((r) => ({
      item_id: Number(r.item_id),
      qty: Number(r.qty),
      unit_cost_rupees: r.cost === '' ? null : r.cost,
    })),
  };
  const update = (i: number, patch: Partial<Row>) =>
    setRows(current.map((r, k) => (k === i ? { ...r, ...patch } : r)));
  const save = (done: string, after?: () => void) =>
    act(`/inventory/opening/${draft.id}/lines`, 'put', body, done, after);
  return (
    <section ref={section} className="card stack" aria-label="Opening stock">
      <h2 className="section-title">Opening stock (draft)</h2>
      <p className="muted">
        Counted on {formatDate(draft.count_date)}. A line with no cost is kept as "cost not set" and is priced
        later by the owner; nothing is guessed.
      </p>
      {formError ? (
        <div className="banner banner-danger" role="alert">
          {formError}
        </div>
      ) : null}
      <table className="table" aria-label="Opening lines">
        <thead>
          <tr>
            <th>Item</th>
            <th>Sheets</th>
            <th>Cost per sheet (rupees, optional)</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {current.map((r, i) => (
            <tr key={i}>
              <td>
                <Select
                  aria-label={`Item ${i + 1}`}
                  value={r.item_id}
                  onChange={(v) => update(i, { item_id: v })}
                  placeholder="Choose..."
                  options={(items.data?.items ?? []).map((x) => ({ value: String(x.id), label: x.label }))}
                />
              </td>
              <td>
                <NumberField
                  aria-label={`Sheets ${i + 1}`}
                  value={r.qty}
                  onChange={(v) => update(i, { qty: v })}
                  decimals={0}
                />
              </td>
              <td>
                <NumberField
                  aria-label={`Cost ${i + 1}`}
                  value={r.cost}
                  onChange={(v) => update(i, { cost: v })}
                  decimals={2}
                />
              </td>
              <td>
                <button
                  type="button"
                  className="btn btn-quiet"
                  onClick={() => setRows(current.filter((_, k) => k !== i))}
                >
                  Remove
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row">
        <button
          type="button"
          className="btn"
          onClick={() => setRows([...current, { item_id: '', qty: '', cost: '' }])}
        >
          Add a line
        </button>
        <button
          type="button"
          className="btn"
          disabled={ledger.isPending}
          onClick={() => {
            if (!focusUnreadableNumber(section.current)) save('Draft saved', () => setRows(null));
          }}
        >
          Save draft
        </button>
        <button
          type="button"
          className="btn btn-primary"
          disabled={ledger.isPending || valid.length === 0}
          onClick={() => {
            if (!focusUnreadableNumber(section.current)) setConfirming(true);
          }}
        >
          Finalize...
        </button>
      </div>
      <ConfirmDialog
        open={confirming}
        title="Finalize the opening stock"
        confirmLabel="Finalize"
        busy={ledger.isPending}
        onCancel={() => setConfirming(false)}
        onConfirm={() =>
          act(`/inventory/opening/${draft.id}/lines`, 'put', body, 'Saved', () =>
            act(`/inventory/opening/${draft.id}/finalize`, 'post', {}, 'Opening stock finalized', () => {
              setConfirming(false);
              setRows(null);
            }),
          )
        }
      >
        <p>
          This puts {valid.length} line(s) into stock. <strong>It cannot be edited afterwards</strong>; later
          corrections are adjustments or counts.
        </p>
      </ConfirmDialog>
    </section>
  );
}

function MaterialsTab() {
  const toast = useToast();
  const list = useMaterials();
  const ledger = useLedger();
  const [name, setName] = useState('');
  const [density, setDensity] = useState('');
  const [edit, setEdit] = useState<Record<number, string>>({});
  const run = (path: string, body: unknown, done: string, after?: () => void) =>
    ledger.mutate(
      { path, body },
      {
        onSuccess: () => {
          toast.success(done);
          after?.();
        },
        onError: (e) => toast.error(errorMessage(e)),
      },
    );
  const add = (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || density === '') return;
    run('/inventory/materials', { name: name.trim(), density }, 'Material added', () => {
      setName('');
      setDensity('');
    });
  };
  return (
    <section className="card stack" aria-label="Materials">
      <h2 className="section-title">Materials</h2>
      <p className="muted">
        Changing a density affects new calculations only. Weights already recorded keep the density they were
        calculated with.
      </p>
      <ul className="plain">
        {(list.data?.items ?? []).map((m) => (
          <li key={m.id} className="row">
            <strong>{m.name}</strong> <span className="muted">{m.density} g/cm³</span>
            <label className="sr-only" htmlFor={`dens-${m.id}`}>
              New density for {m.name}
            </label>
            <NumberField
              id={`dens-${m.id}`}
              value={edit[m.id] ?? ''}
              onChange={(v) => setEdit((x) => ({ ...x, [m.id]: v }))}
              decimals={3}
              placeholder="New density"
            />
            <button
              type="button"
              className="btn"
              disabled={!edit[m.id]}
              onClick={() =>
                run(`/inventory/materials/${m.id}/density`, { density: edit[m.id] }, 'Density changed', () =>
                  setEdit((x) => ({ ...x, [m.id]: '' })),
                )
              }
            >
              Change density
            </button>
          </li>
        ))}
      </ul>
      <form className="row" onSubmit={add}>
        <label className="sr-only" htmlFor="mat-name">
          New material name
        </label>
        <input
          id="mat-name"
          className="control"
          maxLength={64}
          placeholder="New material, e.g. Aluminium"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <label className="sr-only" htmlFor="mat-density">
          Density
        </label>
        <NumberField
          id="mat-density"
          value={density}
          onChange={setDensity}
          decimals={3}
          placeholder="Density g/cm³"
        />
        <button type="submit" className="btn">
          Add material
        </button>
      </form>
    </section>
  );
}
