/**
 * JARVIS, the part that does not care how the words arrived: transcript -> intent -> allowed lookup -> reply.
 * The text box calls `respond` today; a voice service calls the same function later.
 *
 * Lookups go through the `get` it is given, whose type admits just the read paths below. Nothing here writes: a
 * change is only described, and ./actions sends it after a "confirm". Nothing a person types is used as a path.
 * The one owner-only answer is the profit question, from the report only the owner's login is allowed to read;
 * no other reply carries a cost, margin or profit figure.
 */
import { ApiError, NetworkError, type Params } from '../api/client';
import type { InventoryItemOut, InventoryList } from '../api/inventoryTypes';
import type {
  CustomerDetail,
  CustomerListItem,
  Dues,
  JobLifecycle,
  JobOut,
  Page,
  Reference,
  ReportSummary,
} from '../api/types';
import { addDaysISO, todayISO } from '../lib/dates';
import { formatDate, formatRupees } from '../lib/format';
import { MAYBE_SAVED, perform, type Action, type Post } from './actions';
import {
  normalize,
  parseCommand,
  withoutName,
  type CustomerQuestion,
  type Intent,
  type PayMode,
  type Stage,
} from './parse';

export type ReadPath =
  | '/customers'
  | `/customers/${number}`
  | '/dues'
  | '/jobs'
  | '/inventory/items'
  | '/reference'
  | '/reports/summary';
export type Get = <T>(path: ReadPath, params?: Params) => Promise<T>;

export interface Choice {
  label: string;
  /** what typing this would pick it */
  name: string;
  go: () => Promise<Turn>;
}
/** A request that is about one customer. name '' = not said yet. */
type Named = Extract<Intent, { name: string }>;
export interface Reply {
  tone: 'answer' | 'question' | 'refused' | 'error';
  /** one or two sentences that stand on their own (what a voice would say) */
  text: string;
  details?: string[];
  choices?: Choice[];
  link?: { to: string; label: string };
  /** a change waiting for "confirm" */
  confirm?: Action;
}
/** What JARVIS is waiting for: a confirmation, a pick from `choices`, or (neither) a customer name. */
export interface Pending {
  asked?: Named;
  choices: Choice[];
  action?: Action;
  /** a try to save `action` got no reply: it may be saved */
  unsure?: boolean;
}
export interface Turn {
  reply: Reply;
  pending: Pending | null;
  /** something was written: whatever the screens show is now out of date */
  saved?: boolean;
}

const LINES = 10;
const CHOICES = 6;
const PAGE = 1000; // the largest page the API gives

export const EXAMPLES = [
  'Ahmed ka balance kitna hai?',
  'Who owes us money?',
  'Today’s orders',
  'Show order 12',
  '2 mm stock',
];

const done = (reply: Reply, pending: Pending | null = null): Turn => ({ reply, pending });
const answer = (text: string, details?: string[], link?: Reply['link']): Turn =>
  done({ tone: 'answer', text, ...(details ? { details } : {}), ...(link ? { link } : {}) });
const many = (n: number, one: string, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;
const money = (paise: number) => formatRupees(paise, 'paise');

function shown<T>(rows: T[], total: number, line: (row: T) => string): string[] {
  const out = rows.slice(0, LINES).map(line);
  if (total > out.length) out.push(`and ${total - out.length} more`);
  return out;
}

// ---------- which customer ----------
const HONORIFICS = new Set(['bhai', 'bhaiya', 'ji', 'sahab', 'saheb', 'sahib', 'sir', 'mr', 'mrs', 'shri']);

/** Edits between two words, for "Ahmad" / "Ahmed" and "Muhammad" / "Mohammed". */
function distance(a: string, b: string): number {
  let row = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const next = [i];
    for (let j = 1; j <= b.length; j++) {
      next[j] = Math.min(next[j - 1]! + 1, row[j]! + 1, row[j - 1]! + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    row = next;
  }
  return row[b.length]!;
}

const looksLike = (typed: string, word: string) =>
  typed === word ||
  (typed.length >= 3 && word.startsWith(typed)) ||
  (typed.length >= 4 && distance(typed, word) <= (typed.length >= 6 ? 2 : 1));

function resembles(typed: string, name: string): boolean {
  if (typed.replace(/ /g, '') === name.replace(/ /g, '')) return true;
  const words = name.split(' ');
  const asked = typed.split(' ').filter((w) => !HONORIFICS.has(w));
  return asked.length > 0 && asked.every((a) => words.some((w) => looksLike(a, w)));
}

async function allCustomers(get: Get): Promise<CustomerListItem[]> {
  const items: CustomerListItem[] = [];
  for (;;) {
    const page = await get<Page<CustomerListItem>>('/customers', { limit: PAGE, offset: items.length });
    items.push(...page.items);
    if (page.items.length === 0 || items.length >= page.total) return items;
  }
}

const identity = (c: { name: string; place: string | null; phone: string | null }) => {
  const extra = [c.place, c.phone].filter(Boolean).join(', ');
  return extra ? `${c.name} (${extra})` : c.name;
};

/**
 * Only one case goes straight on: the whole name was said and nobody else resembles it. Anything less (another
 * similar name, another spelling, part of a name) is put back to the person, and no money is fetched or prepared.
 */
async function aboutCustomer(asked: Named, get: Get): Promise<Turn> {
  const typed = asked.name;
  const newOrder = asked.kind === 'newOrder';
  if (typed === '') {
    if (newOrder) return answer('Who is the order for? Fill in the form.', undefined, orderForm());
    const what = {
      balance: 'Whose balance?',
      credit: 'Whose credit?',
      customer: 'Which customer?',
      customerOrders: 'Whose orders?',
      payment: 'Who is the payment from?',
    };
    return done(
      { tone: 'question', text: `${what[asked.kind]} Type the customer name.` },
      { asked, choices: [] },
    );
  }
  const everyone = await allCustomers(get);
  const exact = everyone.find((c) => normalize(c.name) === typed);
  const found = everyone.filter((c) => resembles(typed, normalize(c.name)));
  if (exact && found.length <= 1) return forCustomer(asked, exact, get);
  if (found.length === 0) {
    const none = `No customer matches "${typed}".`;
    if (newOrder) return answer(none, ['The order form can add a new customer.'], orderForm());
    return answer(none, asked.kind === 'payment' ? ['Nothing was saved.'] : undefined);
  }

  const ordered = exact ? [exact, ...found.filter((c) => c !== exact)] : found;
  const choices: Choice[] = ordered.slice(0, CHOICES).map((c) => ({
    label: [c.name, c.place, c.phone].filter(Boolean).join(' · '),
    name: normalize(c.name),
    go: () => forCustomer(asked, c, get),
  }));
  const text =
    found.length === 1
      ? `Did you mean ${identity(found[0]!)}?`
      : `${found.length} customers could be "${typed}". Which one?`;
  const details =
    found.length > CHOICES ? [`Showing ${CHOICES}. Type the full name for another one.`] : undefined;
  return done({ tone: 'question', text, choices, ...(details ? { details } : {}) }, { asked, choices });
}

async function forCustomer(asked: Named, c: CustomerListItem, get: Get): Promise<Turn> {
  if (asked.kind === 'payment') return paymentCard(asked, c.id, get);
  if (asked.kind === 'newOrder') return orderFor(c);
  return lookUp(asked.kind, c.id, get);
}

// ---------- changes: only described here ----------
const orderForm = (customer?: string) => ({
  to: customer ? `/orders/new?customer=${encodeURIComponent(customer)}` : '/orders/new',
  label: 'Open the order form',
});

const orderFor = (c: CustomerListItem): Turn =>
  answer(
    `New order for ${identity(c)}.`,
    [
      'Type the sizes and weight in the order form and check the amount there. Nothing is saved until you press Save.',
    ],
    orderForm(c.name),
  );

const HOW_TO_CONFIRM = 'Say “confirm” or press Confirm. Anything else cancels it.';

const confirmation = (text: string, details: string[], action: Action): Turn =>
  done(
    { tone: 'question', text, details: [...details, HOW_TO_CONFIRM], confirm: action },
    { choices: [], action },
  );

/** payment word -> the mode's name in Settings, without spaces */
const MODE_NAMES: Record<PayMode, string> = {
  cash: 'cash',
  upi: 'upi',
  phonepe: 'phonepay',
  gpay: 'googlepay',
  bank: 'banktransfer',
  cheque: 'cheque',
};

async function paymentCard(asked: Extract<Intent, { kind: 'payment' }>, id: number, get: Get): Promise<Turn> {
  const c = await get<CustomerDetail>(`/customers/${id}`);
  let jobId: number | undefined;
  if (asked.orderNo !== null) {
    const found = await get<Page<JobOut>>('/jobs', { q: String(asked.orderNo), limit: PAGE });
    const job = found.items.find((row) => row.order_no === asked.orderNo);
    if (!job || job.customer_id !== c.id) {
      return answer(`Order #${asked.orderNo} is not one of ${c.name}’s orders.`, ['Nothing was saved.']);
    }
    jobId = job.id;
  }
  let mode: { id: number; name: string } | undefined;
  if (asked.mode) {
    const wanted = MODE_NAMES[asked.mode];
    const reference = await get<Reference>('/reference');
    mode = reference.payment_modes.find((m) => m.name.toLowerCase().replace(/[^a-z]/g, '') === wanted);
  }
  const who = identity(c);
  const amount = formatRupees(asked.amount);
  return confirmation(
    `Record ${amount} received from ${who}?`,
    [
      `Outstanding now: ${money(c.outstanding_paise)}`,
      asked.orderNo !== null
        ? `Against order #${asked.orderNo}; anything extra is kept as credit`
        : 'Goes to the oldest unpaid orders first; anything extra is kept as credit',
      `Paid by: ${mode?.name ?? 'not set'}`,
      'Date: today',
    ],
    {
      path: '/payments',
      body: {
        customer_id: c.id,
        amount_rupees: asked.amount,
        ...(jobId ? { job_id: jobId } : {}),
        ...(mode ? { mode_id: mode.id } : {}),
        note: 'Recorded with JARVIS',
      },
      key: crypto.randomUUID(),
      saved: `Recorded ${amount} received from ${who}.`,
      link: { to: `/customers/${c.id}`, label: 'Open customer page' },
      after: async (read) => {
        const now = await read<CustomerDetail>(`/customers/${c.id}`);
        return [
          `Outstanding now: ${money(now.outstanding_paise)}`,
          `Credit held: ${money(now.credit_paise)}`,
        ];
      },
    },
  );
}

async function stockCard(asked: Extract<Intent, { kind: 'stockChange' }>, get: Get): Promise<Turn> {
  const found = await findStock(asked.thickness, asked.words, get);
  if ('reply' in found) return found;
  const sheets = found.rows.filter((i) => i.kind === 'sheet');
  const adding = asked.direction === 'plus';
  const sheetWord = many(asked.qty, 'sheet');
  const card = (item: InventoryItemOut): Turn =>
    confirmation(
      `${adding ? 'Add' : 'Remove'} ${sheetWord} ${adding ? 'to' : 'from'} ${item.label}?`,
      [
        `On hand now: ${item.on_hand}`,
        adding
          ? 'This corrects the count. Stock bought from a supplier goes in as a supplier bill instead.'
          : 'This corrects the count.',
      ],
      {
        path: '/inventory/adjustments',
        body: { item_id: item.id, kind: asked.direction, qty: asked.qty, reason: 'Adjusted with JARVIS' },
        key: crypto.randomUUID(),
        saved: `${adding ? 'Added' : 'Removed'} ${sheetWord} ${adding ? 'to' : 'from'} ${item.label}.`,
        link: { to: '/inventory', label: 'Open inventory' },
        after: async (read) => {
          const { items } = await read<InventoryList>('/inventory/items');
          const now = items.find((i) => i.id === item.id);
          return now ? [`On hand now: ${now.on_hand}`] : [];
        },
      },
    );

  if (sheets.length === 0) return answer('No sheet item matches that.', ['Nothing was saved.']);
  if (sheets.length === 1) return card(sheets[0]!);
  const choices: Choice[] = sheets.slice(0, CHOICES).map((item) => ({
    label: `${item.label} (now ${item.on_hand})`,
    name: normalize(item.label),
    go: () => Promise.resolve(card(item)),
  }));
  const details = sheets.length > CHOICES ? ['Say the material and thickness to narrow it down.'] : undefined;
  return done(
    { tone: 'question', text: 'Which item?', choices, ...(details ? { details } : {}) },
    { choices },
  );
}

async function lookUp(question: CustomerQuestion, id: number, get: Get): Promise<Turn> {
  const c = await get<CustomerDetail>(`/customers/${id}`);
  const who = identity(c);
  const link = { to: `/customers/${c.id}`, label: 'Open customer page' };
  const owed = `Outstanding: ${money(c.outstanding_paise)} on ${many(c.open_orders.length, 'unpaid order')}`;
  const held = `Credit held: ${money(c.credit_paise)} (not subtracted from the balance)`;

  if (question === 'balance') {
    const text =
      c.outstanding_paise > 0 ? `${who} owes ${money(c.outstanding_paise)}.` : `${who} owes nothing.`;
    return answer(text, [owed, held], link);
  }
  if (question === 'credit') {
    const text =
      c.credit_paise > 0 ? `${who} has ${money(c.credit_paise)} credit held.` : `${who} has no credit held.`;
    return answer(text, [owed], link);
  }
  if (question === 'customerOrders') {
    const jobs = await get<Page<JobOut>>('/jobs', { customer_id: c.id, limit: LINES });
    return answer(`${who} has ${many(jobs.total, 'order')}.`, shown(jobs.items, jobs.total, orderLine), link);
  }
  return answer(
    who,
    [
      `Phone: ${c.phone ?? 'not recorded'}`,
      `Place: ${c.place ?? 'not recorded'}`,
      ...(c.notes ? [`Notes: ${c.notes}`] : []),
      owed,
      held,
      ...(c.recent_orders.length ? ['Latest orders:', ...c.recent_orders.slice(0, 5).map(orderLine)] : []),
    ],
    link,
  );
}

// ---------- orders ----------
const STAGE: Record<JobLifecycle, string> = {
  pending: 'pending',
  in_progress: 'in progress',
  completed: 'completed',
  cancelled: 'cancelled',
  legacy: 'stage not recorded',
};

function billed(j: JobOut): string {
  const amount = formatRupees(j.amount_rupees);
  if (j.status === 'PAID') return `${amount} paid`;
  if (j.status === 'DUE') return `${amount}, ${money(j.due_paise)} due`;
  if (j.lifecycle === 'cancelled') return 'no bill';
  return [
    'no bill yet',
    j.expected_amount_rupees != null ? `estimate ${formatRupees(j.expected_amount_rupees)}` : '',
    j.advance_paise > 0 ? `advance ${money(j.advance_paise)}` : '',
  ]
    .filter(Boolean)
    .join(', ');
}

const orderLine = (j: JobOut) =>
  `#${j.order_no} · ${formatDate(j.order_date)} · ${j.customer} · ${STAGE[j.lifecycle]} · ${billed(j)}`;

async function oneOrder(orderNo: number, get: Get): Promise<Turn> {
  // `q` matches names containing the digits too, so the order number is checked here
  const found = await get<Page<JobOut>>('/jobs', { q: String(orderNo), limit: PAGE });
  const j = found.items.find((row) => row.order_no === orderNo);
  if (!j) return answer(`There is no order #${orderNo}.`);
  const head = `Order #${j.order_no} for ${j.customer}`;
  const text =
    j.lifecycle === 'legacy'
      ? `${head} was recorded before production tracking, so whether the work is finished is not recorded.`
      : `${head}: ${STAGE[j.lifecycle]}.`;
  const size =
    j.kind === 'extra_cutting'
      ? 'Extra cutting'
      : `${many(j.pieces ?? 0, 'piece')}, ${j.width_in} × ${j.height_in} in, ${j.thickness_mm} mm`;
  return answer(
    text,
    [
      `Date: ${formatDate(j.order_date)}`,
      size,
      `Money: ${billed(j)}`,
      ...(j.notes ? [`Notes: ${j.notes}`] : []),
    ],
    { to: `/orders/${j.id}`, label: 'Open order' },
  );
}

const ORDERS_LINK = { to: '/orders', label: 'Open orders' };

async function todaysOrders(today: string, get: Get): Promise<Turn> {
  const jobs = await get<Page<JobOut>>('/jobs', { start: today, end: addDaysISO(today, 1), limit: LINES });
  if (jobs.total === 0) return answer('No orders are dated today.', undefined, ORDERS_LINK);
  return answer(
    `${many(jobs.total, 'order is', 'orders are')} dated today.`,
    shown(jobs.items, jobs.total, orderLine),
    ORDERS_LINK,
  );
}

async function ordersByStage(stage: Stage, get: Get): Promise<Turn> {
  const jobs = await get<Page<JobOut>>('/jobs', { lifecycle: stage, limit: LINES });
  return answer(
    `${many(jobs.total, 'order is', 'orders are')} ${STAGE[stage]}.`,
    shown(jobs.items, jobs.total, orderLine),
    ORDERS_LINK,
  );
}

async function allDues(get: Get): Promise<Turn> {
  const d = await get<Dues>('/dues', { limit: LINES });
  if (d.total === 0) return answer('Nobody owes anything.');
  return answer(
    `${many(d.total, 'customer owes', 'customers owe')} ${money(d.total_outstanding_paise)} in total.`,
    shown(d.items, d.total, (r) => `${r.name}: ${money(r.outstanding_paise)}`),
    { to: '/payments', label: 'Open payments and dues' },
  );
}

// ---------- stock ----------
const stockLine = (i: InventoryItemOut) => `${i.label}: ${i.on_hand}${i.low ? ' (low)' : ''}`;

/** The usual short and long names of one material. Plain "steel" is deliberately not MS. */
const materialKey = (text: string) =>
  normalize(text)
    .replace(/\bstainless( steel)?\b/g, 'ss')
    .replace(/\bmild steel\b/g, 'ms')
    .replace(/\bgalvani[sz]ed( iron| steel)?\b/g, 'gi')
    .replace(/\baluminum\b/g, 'aluminium')
    .split(' ');

const INVENTORY_LINK = { to: '/inventory', label: 'Open inventory' };

/** The items a material and thickness name, or the reply saying why there are none. */
async function findStock(
  thickness: number | null,
  words: string[],
  get: Get,
): Promise<{ rows: InventoryItemOut[] } | Turn> {
  const { items } = await get<InventoryList>('/inventory/items');
  const link = INVENTORY_LINK;
  if (items.length === 0) return answer('No stock items are set up in Inventory yet.', undefined, link);

  let rows: InventoryItemOut[] = items;
  if (words.length) {
    const asked = materialKey(words.join(' '));
    rows = rows.filter((i) => {
      const has = materialKey(i.material ?? '');
      return asked.every((w) => has.includes(w));
    });
    if (rows.length === 0) {
      const listed = [...new Set(items.map((i) => i.material).filter(Boolean))].join(', ');
      return done({
        tone: 'question',
        text: `Nothing in Inventory is listed as "${words.join(' ')}".`,
        details: [`Materials listed: ${listed}`],
        link,
      });
    }
  }
  if (thickness !== null) {
    const listed = [...new Set(rows.map((i) => Number(i.thickness_mm)))].sort((a, b) => a - b);
    rows = rows.filter((i) => Number(i.thickness_mm) === thickness);
    if (rows.length === 0) {
      return done({
        tone: 'question',
        text: `No ${thickness} mm stock item is listed.`,
        details: [`Thicknesses listed: ${listed.join(', ')} mm`],
        link,
      });
    }
  }
  return { rows };
}

async function stockOf(thickness: number | null, words: string[], get: Get): Promise<Turn> {
  const found = await findStock(thickness, words, get);
  if ('reply' in found) return found;
  const { rows } = found;
  const sheets = rows.filter((i) => i.kind === 'sheet');
  const offcuts = rows.filter((i) => i.kind === 'offcut');
  const count = (list: InventoryItemOut[]) => list.reduce((n, i) => n + i.on_hand, 0);
  const of = [
    words.length ? [...new Set(rows.map((i) => i.material))].join(', ') : '',
    thickness !== null ? `${thickness} mm` : '',
  ].filter(Boolean);
  return answer(
    `${many(count(sheets), 'sheet')} in stock${of.length ? ` (${of.join(', ')})` : ''}.`,
    [
      ...shown(sheets, sheets.length, stockLine),
      ...(offcuts.length ? [`Offcuts: ${count(offcuts)}`, ...shown(offcuts, offcuts.length, stockLine)] : []),
    ],
    INVENTORY_LINK,
  );
}

/** Low is the dashboard's own flag (at or under the minimum set for the item), not a guess made here. */
async function lowStock(get: Get): Promise<Turn> {
  const { items } = await get<InventoryList>('/inventory/items');
  const low = items.filter((i) => i.low);
  const link = { to: '/inventory', label: 'Open inventory' };
  if (low.length === 0) return answer('No stock item is marked low.', undefined, link);
  return answer(
    `${many(low.length, 'stock item is', 'stock items are')} low.`,
    shown(low, low.length, stockLine),
    link,
  );
}

// ---------- profit (owner) ----------
/** The same report the Reports screen shows; the server refuses it to anyone but the owner. */
async function profit(period: 'today' | 'month', today: string, get: Get): Promise<Turn> {
  const start = period === 'today' ? today : `${today.slice(0, 7)}-01`;
  const r = await get<ReportSummary>('/reports/summary', { start, end: addDaysISO(today, 1) });
  const when = period === 'today' ? 'today' : 'this month so far';
  return answer(
    `Profit ${when} is ${formatRupees(r.profit)}.`,
    [
      `Billed: ${money(r.billed_paise)}`,
      `Margin: ${formatRupees(r.margin)}, plus scrap sold: ${money(r.scrap_sold.amount_paise)}`,
      'Expenses and salaries are not taken off; Finance has the operating profit.',
    ],
    { to: '/reports', label: 'Open reports' },
  );
}

// ---------- the conversation ----------
const CHANGES =
  'I can also record a payment (“Ahmed paid 500”), correct stock (“add 5 sheets 2 mm MS”) and open a new order.';
const HELP = `Ask about customers, balances, credit, orders or stock. For example: ${EXAMPLES.join(' · ')}`;

async function run(intent: Intent, today: string, get: Get): Promise<Turn> {
  switch (intent.kind) {
    case 'balance':
    case 'credit':
    case 'customer':
    case 'customerOrders':
    case 'payment':
    case 'newOrder':
      return aboutCustomer(intent, get);
    case 'stockChange':
      return stockCard(intent, get);
    case 'dues':
      return allDues(get);
    case 'order':
      return oneOrder(intent.orderNo, get);
    case 'todayOrders':
      return todaysOrders(today, get);
    case 'ordersByStage':
      return ordersByStage(intent.stage, get);
    case 'lowStock':
      return lowStock(get);
    case 'profit':
      return profit(intent.period, today, get);
    case 'stock':
      return stockOf(intent.thickness, intent.words, get);
    case 'refused':
      return done({
        tone: 'refused',
        text:
          intent.why ??
          'I can’t do that one. Cancelling, deleting, editing and paying out are done on the normal screens.',
        details: ['Nothing was saved.', CHANGES],
      });
    case 'help':
      return answer(HELP, [CHANGES]);
    default:
      return done({
        tone: 'question',
        text: 'I can’t answer that yet.',
        details: [
          'I cover customers, balances, credit, orders, stock and profit for today or this month. ' +
            'Anything else is on the normal screens.',
          HELP,
        ],
      });
  }
}

async function safely(work: () => Promise<Turn>): Promise<Turn> {
  try {
    return await work();
  } catch (e) {
    const text =
      e instanceof NetworkError
        ? e.message
        : !(e instanceof ApiError)
          ? 'Something went wrong. Please try again.'
          : e.status === 401
            ? 'Your session has ended. Please log in again.'
            : e.status === 403
              ? 'Your account is not allowed to see that.'
              : `Could not look that up: ${e.detail}`;
    return done({ tone: 'error', text });
  }
}

const POSITIONS = [
  ['1', 'first', 'pehla', 'pehle'],
  ['2', 'second', 'dusra', 'doosra'],
  ['3', 'third', 'teesra'],
  ['4', 'fourth'],
  ['5', 'fifth'],
  ['6', 'sixth'],
];

/** Which offered customer a reply means, if it means one. */
function picked(said: string, choices: Choice[]): Choice | undefined {
  const named = choices.find((c) => c.name === said);
  if (named) return named;
  if (choices.length === 1 && /^(yes|y|haan|han|ha|ji|ji haan|ok|okay)$/.test(said)) return choices[0];
  const position = said.replace(/^(the |number |no )/, '').replace(/ (one|wala)$/, '');
  return choices[POSITIONS.findIndex((words) => words.includes(position))];
}

export function choose(choice: Choice): Promise<Turn> {
  return safely(choice.go);
}

const CONFIRM = /^(?:(?:yes|haan|han|ji|ok|okay|pakka) )?confirm(?: (?:it|karo|kar do|kardo|hai))?$/;
const NO = /^(no|nahi|nahin|none|cancel|cancel it|never mind|rehne do|mat karo)$/;
const YES = /^(yes|y|haan|han|ha|ji|ji haan|ok|okay)$/;

/** A plain "confirm" or "cancel": hands-free takes these without "Hey Jarvis" while a change waits. */
export const answersConfirmation = (said: string) => CONFIRM.test(said) || NO.test(said);

/** While a change waits, only "confirm" saves it; a plain yes asks again; anything else drops it. */
async function confirming(
  said: string,
  text: string,
  { action, unsure }: { action: Action; unsure?: boolean },
  get: Get,
  today: string,
  post: Post | undefined,
): Promise<Turn> {
  if (CONFIRM.test(said) && post) return perform(action, post, get, unsure);
  if (NO.test(said)) return answer(`Cancelled. ${unsure ? MAYBE_SAVED : 'Nothing was saved.'}`);
  if (YES.test(said)) {
    return done(
      { tone: 'question', text: 'To save it, say “confirm” or press Confirm.', confirm: action },
      { choices: [], action, unsure },
    );
  }
  const next = await respond(text, null, get, today, post);
  const dropped = unsure ? MAYBE_SAVED : 'The change waiting for confirmation was not saved.';
  return { ...next, reply: { ...next.reply, details: [...(next.reply.details ?? []), dropped] } };
}

export function respond(
  text: string,
  pending: Pending | null,
  get: Get,
  today: string = todayISO(),
  post?: Post,
): Promise<Turn> {
  const said = withoutName(normalize(text));
  if (pending?.action)
    return confirming(said, text, { action: pending.action, unsure: pending.unsure }, get, today, post);
  if (CONFIRM.test(said)) return Promise.resolve(answer('There is nothing waiting to be saved.'));
  let intent = parseCommand(text);
  if (pending) {
    const choice = picked(said, pending.choices);
    if (choice) return choose(choice);
    if (NO.test(said)) return Promise.resolve(answer('Okay, nothing was looked up or saved.'));
    // a short reply that is no command of its own is the name we are waiting for
    if (pending.asked && intent.kind === 'unknown' && said.split(' ').length <= 4) {
      intent = { ...pending.asked, name: said };
    }
  }
  return safely(() => run(intent, today, get));
}
