export const BUSINESS_TYPES = [
  'Retail Shop',
  'Café or Bakery',
  'Wholesale Distributor',
  'Service Studio',
  'Other',
] as const;

export type BusinessType = (typeof BUSINESS_TYPES)[number];

export const FIELD_LIMITS = {
  ownerName: { min: 2, max: 80 },
  businessName: { min: 2, max: 100 },
  username: {
    min: 3,
    max: 32,
    pattern: /^[a-zA-Z0-9._-]+$/,
  },
  email: {
    min: 5,
    max: 160,
    pattern: /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/,
  },
} as const;
