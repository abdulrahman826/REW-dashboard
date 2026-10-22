import { ApiError } from '../../api/client';
import {
  contactPatch,
  customerKey,
  isDuplicateName,
  serverContactErrors,
  validateContact,
} from './customerModel';

const ok = { name: 'Test Customer A', phone: '000 111', place: 'Test Town' };

describe('validateContact', () => {
  it('accepts the contract bounds (name 1-120, phone <= 32, place <= 80)', () => {
    expect(validateContact(ok)).toEqual({});
    expect(validateContact({ name: 'x'.repeat(120), phone: 'p'.repeat(32), place: 'l'.repeat(80) })).toEqual(
      {},
    );
    expect(validateContact({ name: 'A', phone: '', place: '' })).toEqual({});
  });
  it('refuses an empty or whitespace name and over-long values', () => {
    expect(validateContact({ ...ok, name: '   ' }).name).toMatch(/name/i);
    expect(validateContact({ ...ok, name: 'x'.repeat(121) }).name).toMatch(/120/);
    expect(validateContact({ ...ok, phone: 'p'.repeat(33) }).phone).toMatch(/32/);
    expect(validateContact({ ...ok, place: 'l'.repeat(81) }).place).toMatch(/80/);
  });
  it('measures the trimmed text', () => {
    expect(validateContact({ ...ok, name: `  ${'x'.repeat(120)}  ` })).toEqual({});
  });
});

describe('contactPatch', () => {
  it('sends only what changed, trimmed, with a cleared phone or place as null', () => {
    expect(contactPatch(ok, ok)).toEqual({});
    expect(contactPatch(ok, { ...ok, name: ' Test Customer B ' })).toEqual({ name: 'Test Customer B' });
    expect(contactPatch(ok, { ...ok, phone: '', place: 'Elsewhere' })).toEqual({
      phone: null,
      place: 'Elsewhere',
    });
  });
  it('treats null and empty as the same', () => {
    expect(
      contactPatch({ name: 'A', phone: null, place: null }, { name: 'A', phone: '', place: '' }),
    ).toEqual({});
  });
});

describe('server errors', () => {
  it('maps 422 field names to the form fields', () => {
    expect(
      serverContactErrors({ name: 'is required', phone: 'must be at most 32 characters', other: 'x' }),
    ).toEqual({
      name: 'is required',
      phone: 'must be at most 32 characters',
    });
    expect(serverContactErrors(undefined)).toEqual({});
  });
  it('recognises the duplicate-name conflict only (409)', () => {
    expect(isDuplicateName(new ApiError(409, 'A customer with this name exists - merge instead'))).toBe(true);
    expect(isDuplicateName(new ApiError(422, 'x'))).toBe(false);
    expect(isDuplicateName(new Error('x'))).toBe(false);
  });
});

describe('customerKey', () => {
  it('ignores case and repeated spaces like the backend does', () => {
    expect(customerKey('  Test   CUSTOMER a ')).toBe('test customer a');
  });
});
