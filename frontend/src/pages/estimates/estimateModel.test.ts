import {
  blankEstimate,
  estimateCreate,
  estimateRequest,
  fractionToPercent,
  mapEstimateErrors,
  percentToFraction,
  validateEstimate,
  type EstimateValues,
} from './estimateModel';

const filled = (over: Partial<EstimateValues> = {}): EstimateValues => ({
  ...blankEstimate(8.2),
  pieces: '2',
  height: '9',
  width: '88',
  thickness: '3',
  sell: '200',
  sheetCost: '86',
  scrap: '33',
  ...over,
});

describe('loss share conversion', () => {
  it('turns a percentage into an exact fraction string without floats', () => {
    expect(percentToFraction('30')).toBe('0.3');
    expect(percentToFraction('12.5')).toBe('0.125');
    expect(percentToFraction('0')).toBe('0');
    expect(percentToFraction('0.5')).toBe('0.005');
    expect(percentToFraction('99.99')).toBe('0.9999');
    expect(percentToFraction('7')).toBe('0.07');
    expect(percentToFraction('030')).toBe('0.3');
  });
  it('refuses values outside 0 <= x < 100 and non-numbers', () => {
    for (const bad of ['100', '100.5', '-1', '1000', 'abc', '', '  '])
      expect(percentToFraction(bad)).toBeNull();
  });
  it('shows a stored fraction as a percentage', () => {
    expect(fractionToPercent('0.3')).toBe('30');
    expect(fractionToPercent('0.125')).toBe('12.5');
    expect(fractionToPercent('0')).toBe('0');
    expect(fractionToPercent('0.30')).toBe('30');
  });
});

describe('validation', () => {
  it('starts with a 30 % loss share and no other value', () => {
    const v = blankEstimate(8.2);
    expect(v.lossPercent).toBe('30');
    expect(v.density).toBe('8.2');
    expect(blankEstimate(null).density).toBe('');
  });
  it('accepts the workbook vector as owner and as assistant', () => {
    expect(validateEstimate(filled(), { isOwner: true })).toEqual({});
    expect(validateEstimate(filled({ sheetCost: '', scrap: '', density: '' }), { isOwner: false })).toEqual(
      {},
    );
  });
  it('loss share bounds: 0 is fine, 100 and above, negatives and blanks are not', () => {
    expect(validateEstimate(filled({ lossPercent: '0' }), { isOwner: true }).lossPercent).toBeUndefined();
    expect(validateEstimate(filled({ lossPercent: '99.5' }), { isOwner: true }).lossPercent).toBeUndefined();
    expect(validateEstimate(filled({ lossPercent: '100' }), { isOwner: true }).lossPercent).toMatch(
      /less than 100/,
    );
    expect(validateEstimate(filled({ lossPercent: '' }), { isOwner: true }).lossPercent).toMatch(/Enter/);
  });
  it('uses the API bounds for the other fields', () => {
    const e = validateEstimate(
      filled({ pieces: '0', height: '0', width: '10001', thickness: '', sell: '0' }),
      { isOwner: true },
    );
    expect(Object.keys(e).sort()).toEqual(['height', 'pieces', 'sell', 'thickness', 'width']);
    expect(validateEstimate(filled({ pieces: '1.5' }), { isOwner: true }).pieces).toMatch(/whole number/);
  });
  it('owner rates: both or neither; density must be positive', () => {
    expect(validateEstimate(filled({ sheetCost: '', scrap: '' }), { isOwner: true })).toEqual({});
    expect(validateEstimate(filled({ scrap: '' }), { isOwner: true }).scrap).toBeDefined();
    expect(validateEstimate(filled({ density: '0' }), { isOwner: true }).density).toBeDefined();
  });
  it('notes are limited to 500 characters and the customer to 120', () => {
    expect(validateEstimate(filled({ note: 'x'.repeat(501) }), { isOwner: true }).note).toBeDefined();
    expect(validateEstimate(filled({ customer: 'x'.repeat(121) }), { isOwner: true }).customer).toBeDefined();
  });
});

describe('request bodies', () => {
  it('assistant: pieces, sides, thickness, sell price and loss share only', () => {
    const body = estimateRequest(filled({ density: '9', sheetCost: '1', scrap: '2' }), false);
    expect(body).toEqual({
      pieces: 2,
      height_in: '9',
      width_in: '88',
      thickness_mm: '3',
      sell_per_kg: '200',
      loss_share: '0.3',
    });
    const create = estimateCreate(filled({ customer: ' Test Customer A ', note: ' hi ' }), false);
    expect(Object.keys(create).sort()).toEqual([
      'customer_name',
      'height_in',
      'loss_share',
      'note',
      'pieces',
      'sell_per_kg',
      'thickness_mm',
      'width_in',
    ]);
    expect(create.customer_name).toBe('Test Customer A');
    expect(create.note).toBe('hi');
  });
  it('owner: also density and both rates; blank rates are omitted so the Settings defaults apply', () => {
    expect(estimateRequest(filled(), true)).toEqual({
      pieces: 2,
      height_in: '9',
      width_in: '88',
      thickness_mm: '3',
      sell_per_kg: '200',
      loss_share: '0.3',
      density: '8.2',
      sheet_cost_per_kg: '86',
      scrap_per_kg: '33',
    });
    const none = estimateRequest(filled({ sheetCost: '', scrap: '' }), true);
    expect(none).not.toHaveProperty('sheet_cost_per_kg');
    expect(none).not.toHaveProperty('scrap_per_kg');
  });
  it('sends the percentage as a fraction string', () => {
    expect(estimateRequest(filled({ lossPercent: '12.5' }), false)?.loss_share).toBe('0.125');
  });
  it('is null while the inputs are incomplete or invalid, and customer and note are optional', () => {
    expect(estimateRequest(filled({ pieces: '' }), true)).toBeNull();
    expect(estimateRequest(filled({ lossPercent: '100' }), true)).toBeNull();
    const c = estimateCreate(filled(), true);
    expect(c.customer_name).toBeNull();
    expect(c.note).toBeNull();
  });
});

describe('server errors', () => {
  it('maps API field names to form fields with their labels', () => {
    expect(
      mapEstimateErrors({ height_in: 'must be at least 1', loss_share: 'must be at most 1', unknown: 'x' }),
    ).toEqual({ height: 'Height must be at least 1', lossPercent: 'Loss share must be at most 1' });
    expect(mapEstimateErrors(undefined)).toEqual({});
  });
});
