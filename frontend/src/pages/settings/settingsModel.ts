import type { Business, Settings, SettingsUpdate } from '../../api/types';
import { MAX_PASSWORD, MIN_PASSWORD } from '../account/passwordModel';

export const MAX_BUSINESS_TEXT = 500;
export const MAX_DENSITY = 100;
export const MAX_THICKNESS_MM = 1000;
export const MAX_MODE_NAME = 32;

// ---------- Business ----------
export type BusinessField = keyof Business;

/** Only the fields whose text differs from what is saved. */
export function businessChanges(saved: Business, form: Business): Partial<Business> {
  const out: Partial<Business> = {};
  for (const k of Object.keys(saved) as BusinessField[]) if (form[k] !== saved[k]) out[k] = form[k];
  return out;
}

export function validateBusiness(form: Business): Partial<Record<BusinessField, string>> {
  const errors: Partial<Record<BusinessField, string>> = {};
  for (const k of Object.keys(form) as BusinessField[]) {
    if (form[k].length > MAX_BUSINESS_TEXT) errors[k] = `Use at most ${MAX_BUSINESS_TEXT} characters`;
  }
  return errors;
}

// ---------- Rates & density ----------
export interface RatesForm {
  density: string;
  sheet: string;
  scrap: string;
}
export type RatesField = keyof RatesForm;

export function ratesFormOf(s: Settings): RatesForm {
  return {
    density: String(s.density),
    sheet: s.default_sheet_cost_per_kg === null ? '' : String(s.default_sheet_cost_per_kg),
    scrap: s.default_scrap_per_kg === null ? '' : String(s.default_scrap_per_kg),
  };
}

/** Errors, plus the request holding only the numbers that differ from the saved ones. */
export function ratesRequest(
  s: Settings,
  f: RatesForm,
): { errors: Partial<Record<RatesField, string>>; body: SettingsUpdate } {
  const errors: Partial<Record<RatesField, string>> = {};
  const body: SettingsUpdate = {};
  const density = Number(f.density);
  if (f.density === '') errors.density = 'Enter the steel density in g/cm3';
  else if (!(density > 0 && density <= MAX_DENSITY))
    errors.density = `Density must be more than 0 and at most ${MAX_DENSITY}`;
  else if (density !== s.density) body.density = density;

  const rates: [RatesField, number | null, 'default_sheet_cost_per_kg' | 'default_scrap_per_kg', string][] = [
    ['sheet', s.default_sheet_cost_per_kg, 'default_sheet_cost_per_kg', 'sheet cost'],
    ['scrap', s.default_scrap_per_kg, 'default_scrap_per_kg', 'scrap rate'],
  ];
  for (const [field, saved, key, name] of rates) {
    const text = f[field];
    if (text === '') {
      if (saved !== null) errors[field] = `Enter the default ${name} per kg (a saved rate cannot be cleared)`;
      continue;
    }
    const n = Number(text);
    if (!(n >= 0)) errors[field] = 'Rate must be 0 or more';
    else if (n !== saved) body[key] = n;
  }
  return { errors, body };
}

// ---------- Reference data ----------
export function thicknessProblem(text: string, existing: number[]): string | undefined {
  if (text === '') return 'Enter a thickness in mm';
  const mm = Number(text);
  if (!(mm > 0)) return 'Thickness must be more than 0 mm';
  if (mm > MAX_THICKNESS_MM) return `Thickness can be at most ${MAX_THICKNESS_MM} mm`;
  if (existing.includes(mm)) return 'That thickness is already in the list';
  return undefined;
}

export function modeNameProblem(raw: string, others: string[]): string | undefined {
  const name = raw.trim();
  if (name === '') return 'Enter a name';
  if (name.length > MAX_MODE_NAME) return `Use at most ${MAX_MODE_NAME} characters`;
  if (others.some((o) => o.toLowerCase() === name.toLowerCase()))
    return 'A payment mode with that name already exists';
  return undefined;
}

// ---------- Users ----------
export interface NewUserForm {
  username: string;
  password: string;
}
export function validateNewUser(f: NewUserForm): Partial<Record<keyof NewUserForm, string>> {
  const errors: Partial<Record<keyof NewUserForm, string>> = {};
  const name = f.username.trim();
  if (name.length < 3 || name.length > 64) errors.username = 'Username must be 3-64 characters';
  if (f.password.length < MIN_PASSWORD || f.password.length > MAX_PASSWORD)
    errors.password = `Password must be ${MIN_PASSWORD}-${MAX_PASSWORD} characters`;
  return errors;
}
