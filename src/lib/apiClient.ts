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
  id?: string;
  ownerId: string;
  username: string;
  businessName: string;
  ownerName: string;
  businessType: BusinessType;
  email?: string;
}

export interface VoiceBackendState {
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

export interface VoiceBackendEvent {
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
  state?: VoiceBackendState;
  detected?: boolean;
  command?: string;
  awake?: boolean;
  require_wake_word?: boolean;
  ts?: number;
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

  const data = (await res.json().catch(() => ({}))) as { error?: string; detail?: string } & T;
  if (!res.ok) {
    throw new Error(data.detail || data.error || 'Request failed. Please try again.');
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

export interface AastraPendingAction {
  id: number;
  action_type: string;
  summary_text: string;
  diff_preview: Record<string, unknown>;
  status: 'pending' | 'confirmed' | 'cancelled';
  created_at: string;
}

export interface AastraAnalystMetric {
  label: string;
  value: string;
  subtext?: string | null;
  tone: 'neutral' | 'positive' | 'warning' | 'danger';
}

export interface AastraAnalystInsight {
  priority: 'critical' | 'high' | 'medium' | 'opportunity';
  category: string;
  title: string;
  detail: string;
  impact_label: string;
  recommendation: string;
  suggested_prompt: string;
}

export interface AastraAnalystBrief {
  kind:
    | 'business_pulse'
    | 'inventory_summary'
    | 'product_summary'
    | 'financial_summary'
    | 'loan_readiness'
    | 'supplier_research'
    | 'alerts_summary';
  title: string;
  headline: string;
  metrics: AastraAnalystMetric[];
  insights: AastraAnalystInsight[];
}

export interface AastraChatResponse {
  reply: string;
  session_id: string;
  pending_action: AastraPendingAction | null;
  auto_executed?: boolean;
  undo_action_id?: number | null;
  customer_reminder: {
    customer_name: string;
    udharo_balance: number;
    reminder_text: string;
  } | null;
  analysis?: AastraAnalystBrief | null;
  hud_state: string;
  tts_text: string;
}

export interface AastraLoanReadiness {
  tier: 'Bronze' | 'Silver' | 'Gold';
  record_hygiene_score: number;
  eligible_credit_npr: number;
  net_profit: number;
  estimated_profit?: number;
  net_sales?: number;
  net_cash_flow?: number;
  total_revenue: number;
  total_expenses: number;
  inventory_asset_value: number;
  total_udharo_receivable: number;
  unresolved_discrepancy_alerts: number;
  improvement_actions: Array<{
    id: string;
    title: string;
    description: string;
    estimated_credit_unlock_npr: number;
  }>;
  tts_text: string;
}

export interface AastraLiveState {
  connected: boolean;
  demo: boolean;
  health?: {
    status: string;
    database: string;
    llm_provider: string;
    llm_model: string;
  };
  alerts?: {
    summary: { total_active: number; critical_count: number; warning_count: number };
    alerts: Array<{ id: number; severity: string; alert_type: string; message: string }>;
  };
  suggestions?: {
    summary: { total_suggestions: number; high_priority_count: number };
    suggestions: Array<{ id: string; title: string; description: string; suggested_prompt: string }>;
  };
  loanReadiness?: AastraLoanReadiness;
  financialSummary?: {
    net_sales_npr?: number;
    net_cash_flow_npr?: number;
    estimated_profit_npr?: number;
    cost_of_goods_sold_npr?: number;
    operating_expenses_npr?: number;
    inventory_asset_value_npr?: number;
    receivables_npr?: number;
  } | null;
  customersSummary?: {
    total_customers: number;
    customers_with_udharo: number;
    total_udharo_receivable_npr: number;
  };
}

// ---- Workspace Snapshot ----
export async function apiFetchWorkspace(): Promise<{
  inventory: InventoryItem[];
  ledger: LedgerEntry[];
  parties: PartyContact[];
  aastra?: AastraLiveState;
}> {
  return apiRequest<{
    inventory: InventoryItem[];
    ledger: LedgerEntry[];
    parties: PartyContact[];
    aastra?: AastraLiveState;
  }>('/api/workspace');
}

// ---- Live AASTRA Python Backend Bridge (`/api/aastra/*`) ----
export async function apiAastraChat(
  message: string,
  sessionId = 'web-workspace',
  customerId?: number | null
): Promise<AastraChatResponse> {
  const payload: { message: string; session_id: string; customer_id?: number } = {
    message,
    session_id: sessionId,
  };
  if (typeof customerId === 'number' && Number.isFinite(customerId)) {
    payload.customer_id = customerId;
  }
  return apiRequest<AastraChatResponse>('/api/aastra/api/chat', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export interface UnmatchedBillItemDecision {
  name: string;
  action: 'expense_only' | 'add_to_stock';
  selling_price?: number;
  unit?: string;
  category?: string;
}

export async function apiAastraConfirmAction(
  actionId: number,
  options?: {
    unmatched_decisions?: UnmatchedBillItemDecision[];
    bill_mode?: 'purchase' | 'sale';
  }
): Promise<{
  status: string;
  hud_state: string;
  tts_text: string;
}> {
  const init: RequestInit = { method: 'POST' };
  const payload: {
    unmatched_decisions?: UnmatchedBillItemDecision[];
    bill_mode?: 'purchase' | 'sale';
  } = {};
  if (options?.unmatched_decisions && options.unmatched_decisions.length > 0) {
    payload.unmatched_decisions = options.unmatched_decisions;
  }
  if (options?.bill_mode) {
    payload.bill_mode = options.bill_mode;
  }
  if (Object.keys(payload).length > 0) {
    init.body = JSON.stringify(payload);
  }
  return apiRequest<{ status: string; hud_state: string; tts_text: string }>(
    `/api/aastra/api/actions/${actionId}/confirm`,
    init
  );
}

export async function apiAastraUndoAction(actionId: number): Promise<{
  status: string;
  hud_state: string;
  tts_text: string;
}> {
  return apiRequest<{ status: string; hud_state: string; tts_text: string }>(
    `/api/aastra/api/actions/${actionId}/undo`,
    { method: 'POST' }
  );
}

export async function apiAastraCancelAction(actionId: number): Promise<{
  status: string;
  hud_state: string;
  tts_text: string;
}> {
  return apiRequest<{ status: string; hud_state: string; tts_text: string }>(
    `/api/aastra/api/actions/${actionId}/cancel`,
    { method: 'POST' }
  );
}

export interface AastraBillUploadResponse {
  filename: string;
  extracted: {
    vendor_name: string | null;
    bill_number: string | null;
    bill_date: string | null;
    bill_type?: 'purchase' | 'sale';
    line_items: Array<{
      name: string;
      quantity: number;
      unit_price: number;
      printed_line_total: number | null;
    }>;
  };
  audit: {
    has_errors: boolean;
    computed_subtotal: number;
    tax: number;
    computed_total: number;
    printed_total: number | null;
    total_difference: number;
    is_duplicate: boolean;
    issues: Array<{ issue_type: string; severity: string; message: string }>;
  };
  smart_split: {
    matched_items: Array<{
      inventory_name: string;
      quantity_to_add: number;
      unit: string;
      quantity_before: number;
      quantity_after: number;
    }>;
    unmatched_items: Array<{
      name: string;
      quantity: number;
      unit_price: number;
      computed_total: number;
      reason: string;
    }>;
  };
  pending_action: AastraPendingAction;
  hud_state: string;
  tts_text: string;
}

export async function apiAastraUploadBill(file: File): Promise<AastraBillUploadResponse> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch('/api/aastra/api/bills/upload', {
    method: 'POST',
    headers: { 'X-Requested-With': 'aastra', ...(inMemoryToken ? { Authorization: `Bearer ${inMemoryToken}` } : {}) },
    body: form,
    credentials: 'include',
  });
  const data = (await res.json().catch(() => ({}))) as { detail?: string; error?: string };
  if (!res.ok) {
    throw new Error(data.detail || data.error || 'Could not scan paper bill.');
  }
  return data as unknown as AastraBillUploadResponse;
}

export async function apiAastraDemoReset(): Promise<{ status: string; tts_text: string }> {
  return apiRequest<{ status: string; tts_text: string }>('/api/aastra/api/demo/reset', {
    method: 'POST',
  });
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
  inventoryId?: string;
  quantity?: number;
  paymentStatus?: string;
  paidAmount?: number;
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

// ---- Parties (Unified SQLite Customers, Retailers & Customer Space) ----
export interface CustomerSpaceLineItem {
  name: string;
  unit?: string;
  quantity: number;
  unit_price: number;
  total: number;
}

export interface CustomerSpaceLedgerEntry {
  id: number;
  customer_id: number;
  transaction_id: number | null;
  entry_type: 'sale_paid' | 'sale_udharo' | 'sale_partial' | 'payment';
  items: CustomerSpaceLineItem[];
  total_amount: number;
  paid_amount: number;
  udharo_delta: number;
  balance_after: number;
  notes: string;
  created_at: string;
}

export interface PartyDetailResponse {
  party: PartyContact;
  totalBought: number;
  totalPaid: number;
  balanceDue: number;
  orderCount: number;
  purchaseHistory: CustomerSpaceLedgerEntry[];
  paymentHistory: CustomerSpaceLedgerEntry[];
  ledger: CustomerSpaceLedgerEntry[];
}

export async function apiFetchPartyDetail(id: string): Promise<PartyDetailResponse> {
  return apiRequest<PartyDetailResponse>(`/api/parties/${encodeURIComponent(id)}`);
}

export async function apiSaveParty(input: {
  name: string;
  role: PartyRole;
  phone?: string;
  email?: string;
  address?: string;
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
  updates: Partial<
    Pick<PartyContact, 'name' | 'role' | 'phone' | 'email' | 'address' | 'note' | 'isFavorite'>
  >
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

export async function apiRecordPartyPayment(
  id: string,
  input: { amount: number; notes?: string }
): Promise<PartyDetailResponse> {
  return apiRequest<PartyDetailResponse>(`/api/parties/${encodeURIComponent(id)}/payments`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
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

export interface InventoryItemPatch {
  name?: string;
  sku?: string;
  category?: string;
  unit?: string;
  unitCost?: number;
  unitPrice?: number;
  stock?: number;
  expectedStock?: number;
  reorderAt?: number;
  supplier?: string;
}

export async function apiUpdateInventoryItem(
  id: string,
  updates: InventoryItemPatch
): Promise<InventoryItem> {
  const data = await apiRequest<{ item: InventoryItem }>(
    `/api/inventory/${encodeURIComponent(id)}`,
    {
      method: 'PATCH',
      body: JSON.stringify(updates),
    }
  );
  return data.item;
}

export async function apiUpdateInventoryStock(
  id: string,
  stock: number,
  expectedStock: number,
  unitPrice?: number
): Promise<InventoryItem> {
  return apiUpdateInventoryItem(id, { stock, expectedStock, unitPrice });
}

export async function apiDeleteInventoryItem(id: string): Promise<void> {
  await apiRequest<{ ok: boolean }>(`/api/inventory/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
}

// ============================================================================
// PYTHON VOICE BRIDGE (`/api/voice/*` -> port 8765)
// ============================================================================

export async function apiVoiceState(): Promise<VoiceBackendState> {
  try {
    return await apiRequest<VoiceBackendState>('/api/voice/state');
  } catch {
    return { ok: false, backend_ready: false, offline: true, running: false };
  }
}

export async function apiVoiceSetOwner(): Promise<VoiceBackendState> {
  try {
    const res = await apiRequest<{ ok: boolean; state: VoiceBackendState }>('/api/voice/owner', {
      method: 'POST',
      body: JSON.stringify({}),
    });
    return res.state;
  } catch {
    return { ok: false, backend_ready: false, offline: true, running: false };
  }
}

export async function apiVoiceStart(): Promise<VoiceBackendState> {
  const res = await apiRequest<{ ok: boolean; state: VoiceBackendState }>('/api/voice/start', {
    method: 'POST',
    body: JSON.stringify({}),
  });
  return res.state;
}

export async function apiVoiceStop(): Promise<VoiceBackendState> {
  const res = await apiRequest<{ ok: boolean; state: VoiceBackendState }>('/api/voice/stop', {
    method: 'POST',
    body: JSON.stringify({}),
  });
  return res.state;
}

export async function apiVoiceSetMode(mode: 'cloud' | 'local'): Promise<VoiceBackendState> {
  const res = await apiRequest<{ ok: boolean; state: VoiceBackendState }>('/api/voice/mode', {
    method: 'POST',
    body: JSON.stringify({ mode }),
  });
  return res.state;
}

export async function apiVoiceSetLanguage(language: 'en' | 'ne'): Promise<VoiceBackendState> {
  const res = await apiRequest<{ ok: boolean; state: VoiceBackendState }>('/api/voice/language', {
    method: 'POST',
    body: JSON.stringify({ language }),
  });
  return res.state;
}

export async function apiVoiceSendText(
  text: string,
  speakReply = false
): Promise<{ ok: boolean; reply: string; mode?: string; language?: string }> {
  return apiRequest<{ ok: boolean; reply: string; mode?: string; language?: string }>(
    '/api/voice/text',
    {
      method: 'POST',
      body: JSON.stringify({ text, speak_reply: speakReply }),
    }
  );
}

export function apiVoiceSubscribeEvents(
  onEvent: (event: VoiceBackendEvent) => void
): () => void {
  if (typeof EventSource === 'undefined') {
    return () => undefined;
  }
  const es = new EventSource('/api/voice/events');
  es.onmessage = (evt) => {
    try {
      const parsed = JSON.parse(evt.data) as VoiceBackendEvent;
      onEvent(parsed);
    } catch {
      // Ignore malformed chunks
    }
  };
  return () => {
    es.close();
  };
}
