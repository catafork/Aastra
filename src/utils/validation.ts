export const BUSINESS_TYPES = [
  'Retail Shop',
  'Café or Bakery',
  'Wholesale Distributor',
  'Service Studio',
  'Other',
] as const;

export type BusinessType = (typeof BUSINESS_TYPES)[number];

export const WALKTHROUGH_BUSINESS_TYPES = [
  'Retail Shop',
  'Café or Bakery',
  'Wholesale Distributor',
  'Service Studio',
] as const;

// Synchronized verbatim with firebase-blueprint.json & firestore.rules
export const FIELD_LIMITS = {
  username: { min: 3, max: 32, pattern: /^[a-zA-Z0-9._-]+$/ },
  businessName: { min: 2, max: 100 },
  ownerName: { min: 2, max: 80 },
  email: { min: 5, max: 160, pattern: /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/ },
  sku: { min: 2, max: 32, pattern: /^[a-zA-Z0-9_-]+$/ },
  itemName: { min: 2, max: 120 },
  category: { min: 1, max: 50 },
  supplier: { min: 1, max: 100 },
  supplierMin2: { min: 2, max: 100 },
  description: { min: 2, max: 200 },
  dateLabel: { min: 2, max: 30 },
  sender: { min: 1, max: 100 },
  subject: { min: 1, max: 160 },
  preview: { min: 1, max: 400 },
} as const;

export const MAX_STOCK = 1_000_000;
export const MAX_MONEY = 100_000_000;
export const MAX_DELIVERY_DAYS = 365;
export const MAX_MIN_ORDER = 100_000;

/**
 * Accepts either a full email or a plain business username and resolves it to
 * an email identifier suitable for Firebase Email/Password auth.
 */
export function resolveLoginIdentifier(raw: string): {
  email: string;
  username: string;
  valid: boolean;
  error?: string;
} {
  const trimmed = raw.trim().toLowerCase();
  if (!trimmed) {
    return { email: '', username: '', valid: false, error: 'Enter your business username or email.' };
  }
  if (trimmed.includes('@')) {
    if (
      trimmed.length < FIELD_LIMITS.email.min ||
      trimmed.length > FIELD_LIMITS.email.max ||
      !FIELD_LIMITS.email.pattern.test(trimmed)
    ) {
      return { email: '', username: '', valid: false, error: 'Enter a valid email address.' };
    }
    const localPart = trimmed.split('@')[0].replace(/[^a-z0-9._-]/g, '').slice(0, 32);
    const username = localPart.length >= 3 ? localPart : `${localPart}shop`;
    return { email: trimmed, username, valid: true };
  }

  if (
    trimmed.length < FIELD_LIMITS.username.min ||
    trimmed.length > FIELD_LIMITS.username.max ||
    !FIELD_LIMITS.username.pattern.test(trimmed)
  ) {
    return {
      email: '',
      username: '',
      valid: false,
      error: 'Username must be 3–32 characters using letters, numbers, ".", "_", or "-".',
    };
  }
  return {
    email: `${trimmed}@business.aastra.app`,
    username: trimmed,
    valid: true,
  };
}

export function sanitizeUsername(raw: string): string {
  const cleaned = raw
    .trim()
    .toLowerCase()
    .replace(/\s+/g, '-')
    .replace(/[^a-z0-9._-]/g, '')
    .slice(0, FIELD_LIMITS.username.max);
  return cleaned.length >= 3 ? cleaned : 'my-business';
}

export function sanitizeId(prefix: string): string {
  const stamp = Date.now().toString(36);
  const rand = Math.random().toString(36).slice(2, 8);
  return `${prefix}-${stamp}-${rand}`.replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 64);
}

export function sanitizeSku(raw: string): string {
  return raw
    .trim()
    .toUpperCase()
    .replace(/\s+/g, '-')
    .replace(/[^A-Z0-9_-]/g, '')
    .slice(0, FIELD_LIMITS.sku.max);
}

export function clampString(raw: string, maxLen: number): string {
  return raw.trim().slice(0, maxLen);
}

export function clampNumber(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, value));
}
