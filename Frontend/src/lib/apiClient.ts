import type {
  InventoryItem,
  LedgerEntry,
  PartyContact,
  PartyRole,
} from '../utils/aastraEngine';
import type { BusinessType } from '../utils/validation';
import { STARTER_INVENTORY, STARTER_LEDGER, STARTER_PARTIES } from '../data/seedData';

export interface BusinessProfile {
  id: string;
  username: string;
  businessName: string;
  ownerName: string;
  businessType: BusinessType;
  email?: string;
}

interface StoredAccount {
  profile: BusinessProfile;
  salt: string;
  passwordHash: string;
}

interface StoredWorkspace {
  inventory: InventoryItem[];
  ledger: LedgerEntry[];
  parties: PartyContact[];
}

const ACCOUNTS_KEY = 'aastra_local_accounts_v1';
const SESSION_KEY = 'aastra_local_session_v1';
const WORKSPACE_PREFIX = 'aastra_local_workspace_v1_';

function readJson<T>(key: string, fallback: T): T {
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

function writeJson<T>(key: string, value: T): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore storage quota errors
  }
}

async function hashPassword(password: string, salt: string): Promise<string> {
  const input = new TextEncoder().encode(`${salt}:${password}`);
  if (typeof crypto !== 'undefined' && crypto.subtle) {
    const digest = await crypto.subtle.digest('SHA-256', input);
    return Array.from(new Uint8Array(digest))
      .map((b) => b.toString(16).padStart(2, '0'))
      .join('');
  }
  let hash = 0;
  for (let i = 0; i < input.length; i += 1) {
    hash = (hash * 31 + input[i]) >>> 0;
  }
  return hash.toString(16);
}

function generateId(prefix: string): string {
  const rand = Math.random().toString(36).slice(2, 9);
  return `${prefix}-${Date.now().toString(36)}-${rand}`;
}

function getAccounts(): Record<string, StoredAccount> {
  return readJson<Record<string, StoredAccount>>(ACCOUNTS_KEY, {});
}

function saveAccounts(accounts: Record<string, StoredAccount>): void {
  writeJson(ACCOUNTS_KEY, accounts);
}

function getCurrentAccountId(): string | null {
  try {
    return window.localStorage.getItem(SESSION_KEY);
  } catch {
    return null;
  }
}

function requireAccount(): StoredAccount {
  const id = getCurrentAccountId();
  if (!id) throw new Error('Please sign in first.');
  const accounts = getAccounts();
  const found = Object.values(accounts).find((acc) => acc.profile.id === id);
  if (!found) throw new Error('Session expired. Please sign in again.');
  return found;
}

function readWorkspace(accountId: string): StoredWorkspace {
  return readJson<StoredWorkspace>(`${WORKSPACE_PREFIX}${accountId}`, {
    inventory: [],
    ledger: [],
    parties: [],
  });
}

function writeWorkspace(accountId: string, data: StoredWorkspace): void {
  writeJson(`${WORKSPACE_PREFIX}${accountId}`, data);
}

export async function apiFetchMe(): Promise<BusinessProfile | null> {
  const id = getCurrentAccountId();
  if (!id) return null;
  const accounts = getAccounts();
  const found = Object.values(accounts).find((acc) => acc.profile.id === id);
  return found ? found.profile : null;
}

export async function apiLogin(
  username: string,
  password: string
): Promise<{ profile: BusinessProfile }> {
  const key = username.trim().toLowerCase();
  const accounts = getAccounts();
  const account = accounts[key];
  if (!account) {
    throw new Error('No account found with that username.');
  }
  const hash = await hashPassword(password, account.salt);
  if (hash !== account.passwordHash) {
    throw new Error('Incorrect username or password.');
  }
  window.localStorage.setItem(SESSION_KEY, account.profile.id);
  return { profile: account.profile };
}

export async function apiRegister(args: {
  username: string;
  password: string;
  businessName: string;
  ownerName: string;
  businessType: BusinessType;
  email?: string;
}): Promise<{ profile: BusinessProfile }> {
  const key = args.username.trim().toLowerCase();
  const accounts = getAccounts();
  if (accounts[key]) {
    throw new Error('That username is already taken.');
  }
  const salt = generateId('salt');
  const passwordHash = await hashPassword(args.password, salt);
  const profile: BusinessProfile = {
    id: generateId('biz'),
    username: key,
    businessName: args.businessName.trim(),
    ownerName: args.ownerName.trim(),
    businessType: args.businessType,
    ...(args.email ? { email: args.email.trim() } : {}),
  };
  accounts[key] = { profile, salt, passwordHash };
  saveAccounts(accounts);
  writeWorkspace(profile.id, {
    inventory: STARTER_INVENTORY,
    ledger: STARTER_LEDGER,
    parties: STARTER_PARTIES,
  });
  window.localStorage.setItem(SESSION_KEY, profile.id);
  return { profile };
}

export async function apiLogout(): Promise<void> {
  window.localStorage.removeItem(SESSION_KEY);
}

export async function apiUpdateProfile(updates: {
  username: string;
  businessName: string;
  ownerName: string;
  businessType: BusinessType;
}): Promise<BusinessProfile> {
  const current = requireAccount();
  const accounts = getAccounts();
  const oldKey = current.profile.username.toLowerCase();
  const nextKey = updates.username.trim().toLowerCase();

  if (nextKey !== oldKey && accounts[nextKey]) {
    throw new Error('That username is already taken.');
  }

  const nextProfile: BusinessProfile = {
    ...current.profile,
    username: nextKey,
    businessName: updates.businessName.trim(),
    ownerName: updates.ownerName.trim(),
    businessType: updates.businessType,
  };

  if (nextKey !== oldKey) {
    delete accounts[oldKey];
  }
  accounts[nextKey] = { ...current, profile: nextProfile };
  saveAccounts(accounts);
  return nextProfile;
}

export async function apiFetchWorkspace(): Promise<StoredWorkspace> {
  const current = requireAccount();
  return readWorkspace(current.profile.id);
}

export async function apiLoadStarterRecords(): Promise<void> {
  const current = requireAccount();
  writeWorkspace(current.profile.id, {
    inventory: STARTER_INVENTORY,
    ledger: STARTER_LEDGER,
    parties: STARTER_PARTIES,
  });
}

export async function apiAddLedgerEntry(input: {
  description: string;
  category: LedgerEntry['category'];
  amount: number;
  source: LedgerEntry['source'];
  date: string;
  partyName?: string;
  partyRole?: PartyRole;
}): Promise<{ entry: LedgerEntry; party?: PartyContact }> {
  const current = requireAccount();
  const ws = readWorkspace(current.profile.id);
  const entry: LedgerEntry = {
    id: generateId('led'),
    description: input.description,
    category: input.category,
    amount: input.amount,
    source: input.source,
    date: input.date,
    ...(input.partyName ? { partyName: input.partyName } : {}),
  };
  ws.ledger = [entry, ...ws.ledger];

  let upsertedParty: PartyContact | undefined;
  if (input.partyName) {
    const existing = ws.parties.find(
      (p) => p.name.toLowerCase() === input.partyName!.toLowerCase()
    );
    if (!existing) {
      upsertedParty = {
        id: generateId('party'),
        name: input.partyName,
        role:
          input.partyRole ||
          (input.category === 'Purchase' || input.category === 'Purchase Return'
            ? 'Retailer'
            : 'Customer'),
        phone: '',
        note: '',
        isFavorite: false,
      };
      ws.parties = [upsertedParty, ...ws.parties];
    }
  }

  writeWorkspace(current.profile.id, ws);
  return { entry, party: upsertedParty };
}

export async function apiDeleteLedgerEntry(id: string): Promise<void> {
  const current = requireAccount();
  const ws = readWorkspace(current.profile.id);
  ws.ledger = ws.ledger.filter((r) => r.id !== id);
  writeWorkspace(current.profile.id, ws);
}

export async function apiAddInventoryItem(
  input: Omit<InventoryItem, 'id'>
): Promise<InventoryItem> {
  const current = requireAccount();
  const ws = readWorkspace(current.profile.id);
  const item: InventoryItem = {
    ...input,
    id: generateId('inv'),
    sku: input.sku.trim().toUpperCase(),
  };
  ws.inventory = [item, ...ws.inventory];
  writeWorkspace(current.profile.id, ws);
  return item;
}

export async function apiUpdateInventoryStock(id: string, stock: number): Promise<void> {
  const current = requireAccount();
  const ws = readWorkspace(current.profile.id);
  ws.inventory = ws.inventory.map((i) => (i.id === id ? { ...i, stock } : i));
  writeWorkspace(current.profile.id, ws);
}

export async function apiDeleteInventoryItem(id: string): Promise<void> {
  const current = requireAccount();
  const ws = readWorkspace(current.profile.id);
  ws.inventory = ws.inventory.filter((i) => i.id !== id);
  writeWorkspace(current.profile.id, ws);
}

export async function apiSaveParty(input: {
  name: string;
  role: PartyRole;
  phone?: string;
  note?: string;
  isFavorite: boolean;
}): Promise<PartyContact> {
  const current = requireAccount();
  const ws = readWorkspace(current.profile.id);
  const existing = ws.parties.find(
    (p) => p.name.toLowerCase() === input.name.trim().toLowerCase()
  );
  if (existing) {
    const updated: PartyContact = {
      ...existing,
      role: input.role,
      phone: input.phone ?? existing.phone,
      note: input.note ?? existing.note,
      isFavorite: input.isFavorite,
    };
    ws.parties = ws.parties.map((p) => (p.id === existing.id ? updated : p));
    writeWorkspace(current.profile.id, ws);
    return updated;
  }
  const created: PartyContact = {
    id: generateId('party'),
    name: input.name.trim(),
    role: input.role,
    phone: input.phone ?? '',
    note: input.note ?? '',
    isFavorite: input.isFavorite,
  };
  ws.parties = [created, ...ws.parties];
  writeWorkspace(current.profile.id, ws);
  return created;
}

export async function apiUpdateParty(
  id: string,
  updates: Partial<Pick<PartyContact, 'isFavorite' | 'note' | 'phone' | 'role'>>
): Promise<PartyContact> {
  const current = requireAccount();
  const ws = readWorkspace(current.profile.id);
  const existing = ws.parties.find((p) => p.id === id);
  if (!existing) throw new Error('Contact not found.');
  const updated: PartyContact = { ...existing, ...updates };
  ws.parties = ws.parties.map((p) => (p.id === id ? updated : p));
  writeWorkspace(current.profile.id, ws);
  return updated;
}

export async function apiDeleteParty(id: string): Promise<void> {
  const current = requireAccount();
  const ws = readWorkspace(current.profile.id);
  ws.parties = ws.parties.filter((p) => p.id !== id);
  writeWorkspace(current.profile.id, ws);
}
