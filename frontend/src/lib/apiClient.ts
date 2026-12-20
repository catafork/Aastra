import type {
  InventoryItem,
  LedgerEntry,
  PartyContact,
  PartyRole,
} from '../utils/aastraEngine';
import type { BusinessType } from '../utils/validation';

export interface BusinessProfile {
  id: string;
  ownerId?: string;
  username: string;
  businessName: string;
  ownerName: string;
  businessType: BusinessType;
  email?: string;
}

export interface StoredWorkspace {
  inventory: InventoryItem[];
  ledger: LedgerEntry[];
  parties: PartyContact[];
}

export interface AastraBackendState {
  ok: boolean;
  backend_ready: boolean;
  engine_initialized?: boolean;
  offline?: boolean;
  running: boolean;
  awake?: boolean;
  require_wake_word?: boolean;
  mode?: 'cloud' | 'local';
  language?: 'en' | 'ne';
  mic_name?: string;
  nvidia_broadcast?: boolean;
  cloud_key_set?: boolean;
  piper_en_ok?: boolean;
  piper_ne_ok?: boolean;
  ollama_ok?: boolean;
  ollama_detail?: string;
  registered_tools?: string[];
  history_len?: number;
  error?: string | null;
}

export interface AastraBackendEvent {
  type:
    | 'state'
    | 'status'
    | 'turn'
    | 'tool_call'
    | 'error'
    | 'mode_changed'
    | 'language_changed'
    | 'wake_word';
  value?: string;
  role?: 'user' | 'assistant';
  text?: string;
  lang?: string;
  engine?: string;
  ttfa_sec?: number | null;
  mode?: 'cloud' | 'local';
  language?: 'en' | 'ne';
  message?: string;
  name?: string;
  args?: Record<string, unknown>;
  result?: Record<string, unknown>;
  state?: AastraBackendState;
  detected?: boolean;
  command?: string;
  awake?: boolean;
  require_wake_word?: boolean;
  ts?: number;
}

const TOKEN_STORAGE_KEY = 'aastra_session_token_v1';
let memoryToken: string | null = null;

function readStoredToken(): string | null {
  if (memoryToken) return memoryToken;
  try {
    const val = window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
    memoryToken = val || null;
    return memoryToken;
  } catch {
    return null;
  }
}

function saveToken(token: string | null): void {
  memoryToken = token;
  try {
    if (token) {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage restrictions
  }
}

function normalizeProfile(raw: BusinessProfile): BusinessProfile {
  const id = raw.id || raw.ownerId || '';
  return {
    ...raw,
    id,
    ownerId: raw.ownerId || id,
  };
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (!headers.has('Content-Type') && init.body) {
    headers.set('Content-Type', 'application/json');
  }
  headers.set('X-Requested-With', 'aastra');

  const token = readStoredToken();
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const res = await fetch(path, {
    ...init,
    headers,
    credentials: 'include',
  });

  const text = await res.text();
  let data: Record<string, unknown> = {};
  if (text) {
    try {
      data = JSON.parse(text) as Record<string, unknown>;
    } catch {
      data = {};
    }
  }

  if (!res.ok) {
    const errMsg =
      typeof data.error === 'string' && data.error.trim()
        ? data.error
        : `Request failed (${res.status})`;
    throw new Error(errMsg);
  }

  return data as T;
}

// ============================================================================
// AUTH & PROFILE
// ============================================================================

export async function apiFetchMe(): Promise<BusinessProfile | null> {
  try {
    const res = await apiRequest<{ profile: BusinessProfile | null }>('/api/auth/me');
    return res.profile ? normalizeProfile(res.profile) : null;
  } catch {
    return null;
  }
}

export async function apiLogin(
  username: string,
  password: string
): Promise<{ profile: BusinessProfile }> {
  const res = await apiRequest<{ token?: string; profile: BusinessProfile }>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  });
  if (res.token) saveToken(res.token);
  return { profile: normalizeProfile(res.profile) };
}

export async function apiRegister(args: {
  username: string;
  password: string;
  businessName: string;
  ownerName: string;
  businessType: BusinessType;
  email?: string;
}): Promise<{ profile: BusinessProfile }> {
  const res = await apiRequest<{ token?: string; profile: BusinessProfile }>('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify(args),
  });
  if (res.token) saveToken(res.token);
  return { profile: normalizeProfile(res.profile) };
}

export async function apiLogout(): Promise<void> {
  try {
    await apiRequest<{ ok: boolean }>('/api/auth/logout', { method: 'POST' });
  } finally {
    saveToken(null);
  }
}

export async function apiUpdateProfile(updates: {
  username: string;
  businessName: string;
  ownerName: string;
  businessType: BusinessType;
}): Promise<BusinessProfile> {
  const res = await apiRequest<{ profile: BusinessProfile }>('/api/profile', {
    method: 'PATCH',
    body: JSON.stringify(updates),
  });
  return normalizeProfile(res.profile);
}

// ============================================================================
// WORKSPACE SNAPSHOT, LEDGER, INVENTORY & PARTIES
// ============================================================================

export async function apiFetchWorkspace(): Promise<StoredWorkspace> {
  const res = await apiRequest<Partial<StoredWorkspace>>('/api/workspace');
  return {
    inventory: Array.isArray(res.inventory) ? res.inventory : [],
    ledger: Array.isArray(res.ledger) ? res.ledger : [],
    parties: Array.isArray(res.parties) ? res.parties : [],
  };
}

export async function apiLoadStarterRecords(): Promise<void> {
  await apiRequest<{ ok: boolean }>('/api/starter', { method: 'POST' });
}

export async function apiAddLedgerEntry(input: {
  description: string;
  category: LedgerEntry['category'];
  amount: number;
  source: LedgerEntry['source'];
  date: string;
  partyName?: string;
  partyRole?: PartyRole;
  itemName?: string;
  sku?: string;
  units?: number;
}): Promise<{ entry: LedgerEntry; party?: PartyContact; stockItem?: InventoryItem | null }> {
  const res = await apiRequest<{
    entry: LedgerEntry;
    party?: PartyContact | null;
    stockItem?: InventoryItem | null;
  }>('/api/ledger', {
    method: 'POST',
    body: JSON.stringify(input),
  });
  return {
    entry: res.entry,
    ...(res.party ? { party: res.party } : {}),
    ...(res.stockItem ? { stockItem: res.stockItem } : {}),
  };
}

export async function apiDeleteLedgerEntry(id: string): Promise<void> {
  await apiRequest<{ ok: boolean }>(`/api/ledger/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
}

export async function apiAddInventoryItem(
  input: Omit<InventoryItem, 'id'>
): Promise<InventoryItem> {
  const res = await apiRequest<{ item: InventoryItem }>('/api/inventory', {
    method: 'POST',
    body: JSON.stringify(input),
  });
  return res.item;
}

export async function apiUpdateInventoryStock(id: string, stock: number): Promise<void> {
  await apiRequest<{ item: InventoryItem }>(`/api/inventory/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify({ stock }),
  });
}

export async function apiDeleteInventoryItem(id: string): Promise<void> {
  await apiRequest<{ ok: boolean }>(`/api/inventory/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
}

export async function apiSaveParty(input: {
  name: string;
  role: PartyRole;
  phone?: string;
  note?: string;
  isFavorite: boolean;
}): Promise<PartyContact> {
  const res = await apiRequest<{ party: PartyContact }>('/api/parties', {
    method: 'POST',
    body: JSON.stringify(input),
  });
  return res.party;
}

export async function apiUpdateParty(
  id: string,
  updates: Partial<Pick<PartyContact, 'isFavorite' | 'note' | 'phone' | 'role'>>
): Promise<PartyContact> {
  const res = await apiRequest<{ party: PartyContact }>(`/api/parties/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify(updates),
  });
  return res.party;
}

export async function apiDeleteParty(id: string): Promise<void> {
  await apiRequest<{ ok: boolean }>(`/api/parties/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
}

// ============================================================================
// PYTHON VOICE / AI BACKEND BRIDGE (`/api/aastra/*`)
// ============================================================================

export async function apiAastraState(): Promise<AastraBackendState> {
  try {
    return await apiRequest<AastraBackendState>('/api/aastra/state');
  } catch {
    return { ok: false, backend_ready: false, offline: true, running: false };
  }
}

export async function apiAastraStart(): Promise<AastraBackendState> {
  const res = await apiRequest<{ ok: boolean; state: AastraBackendState }>('/api/aastra/start', {
    method: 'POST',
    body: JSON.stringify({}),
  });
  return res.state;
}

export async function apiAastraSetOwner(): Promise<AastraBackendState> {
  try {
    const res = await apiRequest<{ ok: boolean; state: AastraBackendState }>('/api/aastra/owner', {
      method: 'POST',
      body: JSON.stringify({}),
    });
    return res.state;
  } catch {
    return { ok: false, backend_ready: false, offline: true, running: false };
  }
}

export async function apiAastraStop(): Promise<AastraBackendState> {
  const res = await apiRequest<{ ok: boolean; state: AastraBackendState }>('/api/aastra/stop', {
    method: 'POST',
    body: JSON.stringify({}),
  });
  return res.state;
}

export async function apiAastraSetMode(mode: 'cloud' | 'local'): Promise<AastraBackendState> {
  const res = await apiRequest<{ ok: boolean; state: AastraBackendState }>('/api/aastra/mode', {
    method: 'POST',
    body: JSON.stringify({ mode }),
  });
  return res.state;
}

export async function apiAastraSetLanguage(language: 'en' | 'ne'): Promise<AastraBackendState> {
  const res = await apiRequest<{ ok: boolean; state: AastraBackendState }>(
    '/api/aastra/language',
    {
      method: 'POST',
      body: JSON.stringify({ language }),
    }
  );
  return res.state;
}

export async function apiAastraSendText(
  text: string,
  speakReply = false
): Promise<{ ok: boolean; reply: string; mode?: string; language?: string }> {
  return apiRequest<{ ok: boolean; reply: string; mode?: string; language?: string }>(
    '/api/aastra/text',
    {
      method: 'POST',
      body: JSON.stringify({ text, speak_reply: speakReply }),
    }
  );
}

export function apiAastraSubscribeEvents(
  onEvent: (event: AastraBackendEvent) => void
): () => void {
  if (typeof EventSource === 'undefined') {
    return () => undefined;
  }
  const es = new EventSource('/api/aastra/events');
  es.onmessage = (evt) => {
    try {
      const parsed = JSON.parse(evt.data) as AastraBackendEvent;
      onEvent(parsed);
    } catch {
      // Ignore malformed chunks
    }
  };
  return () => {
    es.close();
  };
}
