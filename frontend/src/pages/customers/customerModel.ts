import { ApiError } from '../../api/client';
import type { CustomerPatch } from '../../api/types';

/** Contact fields as typed. Bounds follow docs/API.md: name 1-120 characters, phone <= 32, place <= 80. */
export interface ContactValues {
  name: string;
  phone: string;
  place: string;
}
export type ContactErrors = Partial<Record<keyof ContactValues, string>>;

export const NAME_MAX = 120;
export const PHONE_MAX = 32;
export const PLACE_MAX = 80;

export function validateContact(v: ContactValues): ContactErrors {
  const errors: ContactErrors = {};
  const name = v.name.trim();
  if (name === '') errors.name = 'Enter the customer name';
  else if (name.length > NAME_MAX) errors.name = `Name can be at most ${NAME_MAX} characters`;
  if (v.phone.trim().length > PHONE_MAX) errors.phone = `Phone can be at most ${PHONE_MAX} characters`;
  if (v.place.trim().length > PLACE_MAX) errors.place = `Place can be at most ${PLACE_MAX} characters`;
  return errors;
}

/** Only the fields that changed are sent; a cleared phone or place is sent as null. */
export function contactPatch(
  original: { name: string; phone: string | null; place: string | null },
  v: ContactValues,
): CustomerPatch {
  const patch: CustomerPatch = {};
  const name = v.name.trim();
  if (name !== original.name) patch.name = name;
  const phone = v.phone.trim() || null;
  if (phone !== (original.phone || null)) patch.phone = phone;
  const place = v.place.trim() || null;
  if (place !== (original.place || null)) patch.place = place;
  return patch;
}

/** 422 field names of the API are the form's own names. */
export function serverContactErrors(fieldErrors: Record<string, string> | undefined): ContactErrors {
  const out: ContactErrors = {};
  if (!fieldErrors) return out;
  for (const key of ['name', 'phone', 'place'] as const) {
    const message = fieldErrors[key];
    if (message) out[key] = message;
  }
  return out;
}

/** 409 from `PATCH /customers/{id}`: another customer already has this name (D-12 offers a merge). */
export function isDuplicateName(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409;
}

/** The backend's name identity (whitespace collapsed, case ignored): two names with the same key are one customer. */
export function customerKey(name: string): string {
  return name.split(/\s+/).filter(Boolean).join(' ').toLowerCase();
}
