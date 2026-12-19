/**
 * ============================================================================
 * AASTRA Frontend API Client
 * ============================================================================
 * Thin typed wrapper around `/api/*` endpoints defined in `server.ts`.
 *
 * Security note:
 * - Session tokens are kept in JS memory ONLY (never `localStorage`/`sessionStorage`).
 * - Requests also send `credentials: 'include'` so HttpOnly cookies work across reloads.
 * - Custom header `X-Requested-With: aastra` protects state-changing requests.
 */

import type {
  InventoryItem,
  LedgerCategory,
  LedgerEntry,
  PartyContact,
  PartyRole,
} from '../utils/aastraEngine';
import type { BusinessType } from '../utils/validation';

export interface BusinessProfile {
  ownerId: string;
  username: string;
  businessName: string;
  ownerName: string;
  businessType: BusinessType;
  email?: string;
}

// In-memory session token (fallback when third-party cookies are blocked in iframes)
let inMemoryToken: string | null = null;

export function setAuthToken(token: string | null): void {
  inMemoryToken = token;
}

async function apiRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    'X-Requested-With': 'aastra',
    ...(options.headers as Record<string, string> | undefined),
  };
  if (inMemoryToken) {
    headers.Authorization = `Bearer ${inMemoryToken}`;
  }

  const res = await fetch(path, {
    ...options,
    headers,
    credentials: 'include',
  });

  const data = (await res.json().catch(() => ({}))) as { error?: string } & T;
  if (!res.ok) {
    throw new Error(data.error || 'Request failed. Please try again.');
  }
  return data;
}

// ---- Auth ----
export async function apiLogin(
  username: string,
  password: string
): Promise<{ token: string; profile: BusinessProfile }> {
  const data = await apiRequest<{ token: string; profile: BusinessProfile }>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  });
  setAuthToken(data.token);
  return data;
}

export async function apiRegister(input: {
  username: string;
  password: string;
  businessName: string;
  ownerName: string;
  businessType: BusinessType;
  email?: string;
}): Promise<{ token: string; profile: BusinessProfile }> {
  const data = await apiRequest<{ token: string; profile: BusinessProfile }>('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify(input),
  });
  setAuthToken(data.token);
  return data;
}

export async function apiLogout(): Promise<void> {
  try {
    await apiRequest<{ ok: boolean }>('/api/auth/logout', { method: 'POST' });
  } finally {
    setAuthToken(null);
  }
}

export async function apiFetchMe(): Promise<BusinessProfile | null> {
  try {
    const data = await apiRequest<{ profile: BusinessProfile | null }>('/api/auth/me');
    return data.profile ?? null;
  } catch {
    return null;
  }
}

// ---- Profile ----
export async function apiUpdateProfile(updates: {
  username: string;
  businessName: string;
  ownerName: string;
  businessType: BusinessType;
}): Promise<BusinessProfile> {
  const data = await apiRequest<{ profile: BusinessProfile }>('/api/profile', {
    method: 'PATCH',
    body: JSON.stringify(updates),
  });
  return data.profile;
}

// ---- Workspace Snapshot ----
export async function apiFetchWorkspace(): Promise<{
  inventory: InventoryItem[];
  ledger: LedgerEntry[];
  parties: PartyContact[];
}> {
  return apiRequest<{
    inventory: InventoryItem[];
    ledger: LedgerEntry[];
    parties: PartyContact[];
  }>('/api/workspace');
}

// ---- Ledger ----
export async function apiAddLedgerEntry(entry: {
  description: string;
  category: LedgerCategory;
  amount: number;
  source: LedgerEntry['source'];
  date: string;
  partyName?: string;
  partyRole?: PartyRole;
}): Promise<{ entry: LedgerEntry; party: PartyContact | null }> {
  return apiRequest<{ entry: LedgerEntry; party: PartyContact | null }>('/api/ledger', {
    method: 'POST',
    body: JSON.stringify(entry),
  });
}

export async function apiDeleteLedgerEntry(id: string): Promise<void> {
  await apiRequest<{ ok: boolean }>(`/api/ledger/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
}

// ---- Parties (Customers & Retailers with Favorites) ----
export async function apiSaveParty(input: {
  name: string;
  role: PartyRole;
  phone?: string;
  note?: string;
  isFavorite?: boolean;
}): Promise<PartyContact> {
  const data = await apiRequest<{ party: PartyContact }>('/api/parties', {
    method: 'POST',
    body: JSON.stringify(input),
  });
  return data.party;
}

export async function apiUpdateParty(
  id: string,
  updates: Partial<Pick<PartyContact, 'name' | 'role' | 'phone' | 'note' | 'isFavorite'>>
): Promise<PartyContact> {
  const data = await apiRequest<{ party: PartyContact }>(
    `/api/parties/${encodeURIComponent(id)}`,
    {
      method: 'PATCH',
      body: JSON.stringify(updates),
    }
  );
  return data.party;
}

export async function apiDeleteParty(id: string): Promise<void> {
  await apiRequest<{ ok: boolean }>(`/api/parties/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
}

// ---- Inventory ----
export async function apiAddInventoryItem(item: Omit<InventoryItem, 'id'>): Promise<InventoryItem> {
  const data = await apiRequest<{ item: InventoryItem }>('/api/inventory', {
    method: 'POST',
    body: JSON.stringify(item),
  });
  return data.item;
}

export async function apiUpdateInventoryStock(id: string, stock: number): Promise<InventoryItem> {
  const data = await apiRequest<{ item: InventoryItem }>(
    `/api/inventory/${encodeURIComponent(id)}`,
    {
      method: 'PATCH',
      body: JSON.stringify({ stock }),
    }
  );
  return data.item;
}

export async function apiDeleteInventoryItem(id: string): Promise<void> {
  await apiRequest<{ ok: boolean }>(`/api/inventory/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
}

// ---- Starter Records ----
export async function apiLoadStarterRecords(): Promise<void> {
  await apiRequest<{ ok: boolean }>('/api/starter', { method: 'POST' });
}
