import type { JobOut, OrderDraft, Reference } from '../../api/types';
import {
  afterSaveAndNew,
  blankValues,
  calcPayload,
  createPayload,
  extraPayload,
  isDirty,
  mapServerErrors,
  patchPayload,
  validate,
  valuesFromDraft,
  valuesFromJob,
  type FormValues,
} from './orderFormModel';

const reference: Reference = {
  density: 8.2,
  thickness_mm: [1, 1.5, 2],
  payment_modes: [{ id: 1, name: 'Cash' }],
  business: { name: '', address: '', phone: '', quote_footer: '' },
  rates_configured: true,
  rounding: 'half-up (provisional)',
};
const filled: FormValues = {
  ...blankValues('2026-10-22', 8.2),
  customer: 'Test Customer A',
  width: '12',
  height: '48',
  thickness: '2',
  pieces: '2',
  weight: '10',
  price: '145',
};
const owner = { isOwner: true };
const assistant = { isOwner: false };

describe('validate', () => {
  it('a blank form names every required field', () => {
    const errors = validate(blankValues('2026-10-22', 8.2), assistant);
    expect(Object.keys(errors).sort()).toEqual([
      'customer',
      'height',
      'pieces',
      'price',
      'thickness',
      'weight',
      'width',
    ]);
    expect(errors.weight).toBe('Enter the measured weight in kg');
  });

  it('a complete form has no errors', () => {
    expect(validate(filled, assistant)).toEqual({});
    expect(validate({ ...filled, sheetCost: '70', scrap: '33' }, owner)).toEqual({});
  });

  it('applies the API bounds', () => {
    const e = validate(
      { ...filled, width: '0', height: '10001', thickness: '1001', weight: '0', price: '-1' },
      assistant,
    );
    expect(e.width).toBe('Width must be more than 0');
    expect(e.height).toBe('Height can be at most 10,000');
    expect(e.thickness).toBe('Thickness can be at most 1,000');
    expect(e.weight).toBe('Measured weight must be more than 0');
    expect(e.price).toBe('Price per kg must be more than 0');
  });

  it('pieces must be a whole number from 1', () => {
    expect(validate({ ...filled, pieces: '1.5' }, assistant).pieces).toBe('Pieces must be a whole number');
    expect(validate({ ...filled, pieces: '0' }, assistant).pieces).toBe('Pieces must be at least 1');
    expect(validate({ ...filled, pieces: '1000001' }, assistant).pieces).toBe(
      'Pieces can be at most 10,00,000',
    );
  });

  it('customer is required and at most 120 characters', () => {
    expect(validate({ ...filled, customer: '   ' }, assistant).customer).toBe('Enter the customer name');
    expect(validate({ ...filled, customer: 'x'.repeat(121) }, assistant).customer).toMatch(/at most 120/);
  });

  it('the owner enters both rates or neither', () => {
    const one = validate({ ...filled, sheetCost: '70', scrap: '' }, owner);
    expect(one.scrap).toMatch(/clear both rates/);
    expect(one.sheetCost).toBeUndefined();
    expect(validate({ ...filled, sheetCost: '', scrap: '' }, owner)).toEqual({});
    expect(validate({ ...filled, sheetCost: '-1', scrap: '0' }, owner).sheetCost).toMatch(/at least 0/);
  });

  it('density must be above 0 and at most 100 (owner only)', () => {
    expect(validate({ ...filled, density: '0' }, owner).density).toMatch(/more than 0/);
    expect(validate({ ...filled, density: '101' }, owner).density).toMatch(/at most 100/);
    expect(validate({ ...filled, density: '0' }, assistant).density).toBeUndefined();
  });

  it('an extra cutting order needs a whole-rupee amount and nothing about size or weight', () => {
    const extra = { ...blankValues('2026-10-22', 8.2), extra: true, customer: 'Test Customer A' };
    expect(validate(extra, assistant)).toEqual({ amount: 'Enter the amount in whole rupees' });
    expect(validate({ ...extra, amount: '12.5' }, assistant).amount).toBe('Amount must be a whole number');
    expect(validate({ ...extra, amount: '500' }, assistant)).toEqual({});
  });

  it('rejects an impossible date and over-long notes', () => {
    expect(validate({ ...filled, date: '2026-02-30' }, assistant).date).toBe('Enter a valid date');
    expect(validate({ ...filled, notes: 'n'.repeat(501) }, assistant).notes).toMatch(/at most 500/);
  });
});

describe('payloads', () => {
  it('the assistant never sends rates or density', () => {
    const body = calcPayload({ ...filled, sheetCost: '70', scrap: '33', density: '7.9' }, false);
    expect(body).toEqual({
      width_in: '12',
      height_in: '48',
      thickness_mm: '2',
      pieces: 2,
      weight_kg: '10',
      price_per_kg: '145',
    });
    const create = createPayload({ ...filled, sheetCost: '70', scrap: '33', density: '7.9' }, false, null);
    expect(Object.keys(create)).not.toEqual(expect.arrayContaining(['sheet_cost_per_kg']));
    expect(create).not.toHaveProperty('density');
    expect(create).not.toHaveProperty('scrap_per_kg');
  });

  it('the owner sends rates and density as typed (decimal strings)', () => {
    expect(calcPayload({ ...filled, sheetCost: '70', scrap: '33', density: '7.9' }, true)).toEqual({
      width_in: '12',
      height_in: '48',
      thickness_mm: '2',
      pieces: 2,
      weight_kg: '10',
      price_per_kg: '145',
      sheet_cost_per_kg: '70',
      scrap_per_kg: '33',
      density: '7.9',
    });
  });

  it('owner with both rates empty sends none, so the API uses the Settings defaults', () => {
    const body = calcPayload({ ...filled, sheetCost: '', scrap: '' }, true);
    expect(body).not.toHaveProperty('sheet_cost_per_kg');
    expect(body).toHaveProperty('density', '8.2');
  });

  it('is null while the inputs are incomplete or extra cutting', () => {
    expect(calcPayload({ ...filled, weight: '' }, false)).toBeNull();
    expect(calcPayload({ ...filled, extra: true }, false)).toBeNull();
    expect(calcPayload({ ...filled, sheetCost: '70', scrap: '' }, true)).toBeNull();
  });

  it('create carries the customer, date, mode, paid flag, notes and estimate', () => {
    expect(createPayload({ ...filled, modeId: '2', paid: true, notes: ' note ' }, false, 9)).toMatchObject({
      customer_name: 'Test Customer A',
      order_date: '2026-10-22',
      payment_mode_id: 2,
      paid: true,
      notes: 'note',
      estimate_id: 9,
    });
  });

  it('extra cutting create', () => {
    expect(
      extraPayload({ ...blankValues('2026-10-22', null), extra: true, customer: 'B', amount: '750' }),
    ).toEqual({
      customer_name: 'B',
      order_date: '2026-10-22',
      amount_rupees: 750,
      payment_mode_id: null,
      paid: false,
      notes: null,
    });
  });

  it('edit: unchanged rates and density are not sent (sending rates marks them as entered)', () => {
    const initial = { ...filled, sheetCost: '70', scrap: '33', density: '8.2' };
    const same = patchPayload({ ...initial, weight: '11' }, initial, true);
    // only what this person changed: a form opened earlier must not undo what somebody else saved since
    expect(same).toEqual({ weight_kg: '11' });
    const changed = patchPayload({ ...initial, sheetCost: '71' }, initial, true);
    expect(changed).toMatchObject({ sheet_cost_per_kg: '71', scrap_per_kg: '33' });
    expect(patchPayload({ ...initial, density: '7.9' }, initial, true)).toMatchObject({ density: '7.9' });
    expect(patchPayload({ ...initial, reviewed: true }, initial, true)).toMatchObject({
      sheet_cost_per_kg: '70',
      scrap_per_kg: '33',
    });
  });

  it('edit by the assistant sends no owner field even if the form carries them', () => {
    const initial = { ...filled, sheetCost: '70', scrap: '33', density: '8.2' };
    const body = patchPayload({ ...initial, sheetCost: '1', density: '9', reviewed: true }, initial, false);
    expect(body).not.toHaveProperty('sheet_cost_per_kg');
    expect(body).not.toHaveProperty('scrap_per_kg');
    expect(body).not.toHaveProperty('density');
  });

  it('edit clears notes and mode with null', () => {
    const before = { ...filled, notes: 'old', modeId: '1' };
    expect(patchPayload({ ...before, notes: '', modeId: '' }, before, false)).toEqual({
      notes: null,
      payment_mode_id: null,
    });
  });

  it('edit of an extra cutting order sends the amount only', () => {
    const extra = { ...blankValues('2026-10-22', null), extra: true, customer: 'B', amount: '750' };
    expect(patchPayload({ ...extra, amount: '800' }, extra, true)).toEqual({ amount_rupees: 800 });
  });

  it('edit: saving only a note sends only the note, never the weight or the price again', () => {
    expect(patchPayload({ ...filled, notes: 'call first' }, filled, true)).toEqual({ notes: 'call first' });
    const extra = { ...blankValues('2026-10-22', null), extra: true, customer: 'B', amount: '750' };
    expect(patchPayload({ ...extra, notes: 'x' }, extra, true)).toEqual({ notes: 'x' });
    expect(patchPayload(filled, filled, true)).toEqual({});
  });
});

describe('server errors, Save & New, dirty', () => {
  it('maps API field names onto form fields with the label in front', () => {
    expect(
      mapServerErrors({
        pieces: 'must be at least 1',
        weight_kg: 'is required',
        order_date: 'must be a valid date (YYYY-MM-DD)',
        mystery: 'x',
      }),
    ).toEqual({
      pieces: 'Pieces must be at least 1',
      weight: 'Measured weight is required',
      date: 'Order date must be a valid date (YYYY-MM-DD)',
    });
    expect(mapServerErrors(undefined)).toEqual({});
  });

  it('Save & New clears the order but keeps the date, payment mode, rates and density', () => {
    const next = afterSaveAndNew({
      ...filled,
      modeId: '2',
      paid: true,
      notes: 'n',
      sheetCost: '70',
      scrap: '33',
      density: '7.9',
      date: '2026-10-20',
    });
    expect(next).toMatchObject({
      customer: '',
      width: '',
      weight: '',
      paid: false,
      notes: '',
      date: '2026-10-20',
      modeId: '2',
      sheetCost: '70',
      scrap: '33',
      density: '7.9',
    });
  });

  it('knows when the form differs from where it started', () => {
    expect(isDirty(filled, filled)).toBe(false);
    expect(isDirty({ ...filled, notes: 'x' }, filled)).toBe(true);
  });
});

describe('form values from data', () => {
  const job = {
    kind: 'cut',
    customer: 'Test Customer A',
    order_date: '2026-10-01',
    width_in: 12,
    height_in: 48,
    thickness_mm: 2.5,
    pieces: 2,
    weight_kg: 10,
    price_per_kg: 145,
    density: 7.9,
    amount_rupees: 1450,
    payment_mode_id: 1,
    notes: null,
    sheet_cost_per_kg: 70,
    scrap_per_kg: 33,
  } as JobOut;

  it('an order edit starts from the stored values; a thickness outside the list goes in the "other" box', () => {
    const v = valuesFromJob(job, reference);
    expect(v).toMatchObject({
      customer: 'Test Customer A',
      width: '12',
      thickness: '2.5',
      otherThickness: true,
      density: '7.9',
      sheetCost: '70',
      modeId: '1',
    });
    expect(valuesFromJob({ ...job, thickness_mm: 2 }, reference).otherThickness).toBe(false);
  });

  it('an estimate draft fills the inputs but leaves the weight empty', () => {
    const draft: OrderDraft = {
      customer_name: null,
      width_in: 12,
      height_in: 48,
      thickness_mm: 2,
      pieces: 3,
      price_per_kg: 150,
      estimate_id: 4,
      forecast_weight_kg: 6.35,
    };
    const v = valuesFromDraft(draft, reference, '2026-10-22');
    expect(v).toMatchObject({
      customer: '',
      width: '12',
      pieces: '3',
      price: '150',
      weight: '',
      density: '8.2',
    });
  });
});
