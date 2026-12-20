/**
 * Express serves the React site and authenticates the workspace API.
 * Account/session data lives in the local JSON file.
 * All stock, transactions, parties, favourites, and balances live solely in FastAPI's SQLite store.
 */
import { createServer } from 'node:http';
import express, { type Request, type Response, type NextFunction } from 'express';
import { spawn, type ChildProcess } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import dotenv from 'dotenv';
import { createServer as createViteServer } from 'vite';

dotenv.config();
dotenv.config({ path: path.resolve(process.cwd(), 'backend', '.env'), override: false });

const PORT = Number(process.env.PORT || 3000);
const IS_PROD = process.env.NODE_ENV === 'production';
const AASTRA_BACKEND_URL = (process.env.AASTRA_BACKEND_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');
const VOICE_BACKEND_URL = (process.env.AASTRA_VOICE_BACKEND_URL || 'http://127.0.0.1:8765').replace(/\/+$/, '');

// Data file path strictly confined inside `./data` to prevent path traversal.
// TODO (Backend): Swap this path for `DATABASE_URL` when migrating to SQLite/Postgres.
const DATA_DIR = path.resolve(process.env.AASTRA_DATA_DIR || 'data');
const DB_FILE = path.resolve(DATA_DIR, 'aastra-store.json');
if (!DB_FILE.startsWith(DATA_DIR + path.sep)) {
  throw new Error('Invalid database file path.');
}

// ----------------------------------------------------------------------------
// Validation Whitelists (keep in sync with `src/utils/aastraEngine.ts` & `validation.ts`)
// ----------------------------------------------------------------------------
const VALID_BUSINESS_TYPES = new Set([
  'Retail Shop',
  'Café or Bakery',
  'Wholesale Distributor',
  'Service Studio',
  'Other',
]);

const VALID_LEDGER_CATEGORIES = new Set([
  'Sale',
  'Sales Return',
  'Purchase',
  'Purchase Return',
  'Expense',
  'Other Income',
]);

const VALID_PARTY_ROLES = new Set(['Customer', 'Retailer']);
const VALID_SOURCES = new Set(['Voice', 'Invoice OCR', 'Manual']);

// ----------------------------------------------------------------------------
// Database Record Types (1:1 blueprint for future SQL tables)
// ----------------------------------------------------------------------------
interface UserRecord {
  id: string;
  username: string;
  isDemo?: boolean;
  passwordSalt: string;
  passwordHash: string;
  businessName: string;
  ownerName: string;
  businessType: string;
  email: string;
  createdAt: string;
  updatedAt: string;
}

interface SessionRecord {
  tokenHash: string;
  userId: string;
  createdAt: string;
  expiresAt: number;
}

interface InventoryRecord {
  id: string;
  ownerId: string; // Foreign key -> users.id
  sku: string;
  name: string;
  category: string;
  unit?: string;
  unitCost?: number;
  stock: number;
  reorderAt: number;
  unitPrice: number;
  supplier: string;
}

interface LedgerRecord {
  id: string;
  ownerId: string; // Foreign key -> users.id
  date: string;
  description: string;
  category: string;
  amount: number;
  cogs?: number;
  paidAmount?: number;
  customerId?: string;
  isPayment?: boolean;
  items?: Array<{name: string; quantity: number; unit_price: number; unit_cost?: number; total: number}>;
  source: string;
  partyName?: string; // Optional link to a Customer or Retailer name
  createdAt: number;
}

/**
 * Customer or Retailer contact record mapped directly from SQLite.
 */
interface PartyRecord {
  id: string;
  ownerId: string; // Foreign key -> users.id
  name: string;
  role: 'Customer' | 'Retailer';
  phone: string;
  email: string;
  address: string;
  note: string;
  balance?: number;
  totalPaid?: number;
  totalPurchases?: number;
  orderCount?: number;
  isFavorite: boolean;
  createdAt: string;
}

interface BackendCustomerSummary {
  id: number;
  name: string;
  phone: string;
  email?: string;
  address: string;
  udharo_balance: number;
  total_purchases: number;
  total_paid: number;
  order_count?: number;
  notes: string;
  party_type?: 'customer' | 'retailer';
  is_favorite?: boolean;
  created_at: string;
}

function mapBackendParty(uid: string, cust: BackendCustomerSummary): PartyRecord {
  return {
    id: `aastra-cust-${cust.id}`,
    ownerId: uid,
    name: cust.name,
    role: cust.party_type === 'retailer' ? 'Retailer' : 'Customer',
    phone: cust.phone || '',
    email: cust.email || '',
    address: cust.address || '',
    balance: cust.udharo_balance,
    totalPaid: cust.total_paid,
    totalPurchases: cust.total_purchases,
    orderCount: cust.order_count ?? 0,
    note: cust.notes || '',
    isFavorite: Boolean(cust.is_favorite),
    createdAt: cust.created_at,
  };
}

interface DatabaseState {
  users: UserRecord[];
  sessions: SessionRecord[];
}

function emptyDb(): DatabaseState {
  return { users: [], sessions: [] };
}

function loadDb(): DatabaseState {
  try {
    if (!fs.existsSync(DATA_DIR)) {
      fs.mkdirSync(DATA_DIR, { recursive: true });
    }
    if (!fs.existsSync(DB_FILE)) {
      return emptyDb();
    }
    const raw = fs.readFileSync(DB_FILE, 'utf8');
    const parsed = JSON.parse(raw) as Partial<DatabaseState>;
    return {
      users: Array.isArray(parsed.users) ? parsed.users : [],
      sessions: Array.isArray(parsed.sessions) ? parsed.sessions : [],
    };
  } catch {
    throw new Error("Cannot read account data. Restore the store before restarting.");
  }
}

/**
 * Atomic write via temp file + rename so crashes never corrupt `aastra-store.json`.
 * TODO (Backend): Remove once switched to transactional SQL queries.
 */
function saveDb(state: DatabaseState): void {
  if (!fs.existsSync(DATA_DIR)) {
    fs.mkdirSync(DATA_DIR, { recursive: true });
  }
  const tempPath = path.resolve(DATA_DIR, `aastra-store.${crypto.randomUUID()}.tmp`);
  if (!tempPath.startsWith(DATA_DIR + path.sep)) {
    throw new Error('Invalid temp path.');
  }
  fs.writeFileSync(tempPath, JSON.stringify(state, null, 2), 'utf8');
  fs.renameSync(tempPath, DB_FILE);
}

const db = loadDb();

// Purge expired sessions on boot
const nowMs = Date.now();
db.sessions = db.sessions.filter((s) => s.expiresAt > nowMs);
saveDb(db);

// ----------------------------------------------------------------------------
// Password & Token Crypto Helpers
// ----------------------------------------------------------------------------
function hashPassword(password: string, salt: string): string {
  return crypto.scryptSync(password, salt, 64).toString('hex');
}

function verifyPassword(password: string, salt: string, expectedHex: string): boolean {
  const actualBuf = Buffer.from(hashPassword(password, salt), 'hex');
  const expectedBuf = Buffer.from(expectedHex, 'hex');
  if (actualBuf.length !== expectedBuf.length) return false;
  return crypto.timingSafeEqual(actualBuf, expectedBuf);
}

function hashToken(token: string): string {
  return crypto.createHash('sha256').update(token).digest('hex');
}

function safeId(prefix: string): string {
  return `${prefix}-${crypto.randomBytes(8).toString('hex')}`;
}

/** Strip sensitive fields (`passwordSalt`, `passwordHash`) before sending to client. */
function toPublicProfile(user: UserRecord) {
  return {
    id: user.id,
    ownerId: user.id,
    username: user.username,
    businessName: user.businessName,
    ownerName: user.ownerName,
    businessType: user.businessType,
    email: user.email,
  };
}

// ----------------------------------------------------------------------------
// Input Sanitization Helpers
// ----------------------------------------------------------------------------
function clampText(raw: unknown, max: number): string {
  return typeof raw === 'string' ? raw.trim().slice(0, max) : '';
}

function clampNumber(raw: unknown, min: number, max: number): number | null {
  const num = typeof raw === 'number' ? raw : Number(raw);
  if (!Number.isFinite(num) || num < min || num > max) return null;
  return Math.round(num * 100) / 100;
}

function normalizeUsername(raw: unknown): string {
  return typeof raw === 'string' ? raw.trim().toLowerCase() : '';
}

const USERNAME_RE = /^[a-z0-9._-]{3,32}$/;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const SKU_RE = /^[A-Za-z0-9_-]{2,32}$/;

// ----------------------------------------------------------------------------
// Session Cookie & CSRF Middleware
// ----------------------------------------------------------------------------
const SESSION_COOKIE = 'aastra_session';
const SESSION_TTL_MS = 1000 * 60 * 60 * 24 * 14; // 14 days

function parseCookies(cookieHeader: string | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  if (!cookieHeader) return out;
  for (const part of cookieHeader.split(';')) {
    const idx = part.indexOf('=');
    if (idx <= 0) continue;
    const key = part.slice(0, idx).trim();
    const val = part.slice(idx + 1).trim();
    out[key] = decodeURIComponent(val);
  }
  return out;
}

function getRequestToken(req: Request): string | null {
  // Prefer explicit Authorization header (works reliably inside cross-site iframes)
  const authHeader = req.headers.authorization;
  if (typeof authHeader === 'string' && authHeader.startsWith('Bearer ')) {
    const bearer = authHeader.slice(7).trim();
    if (bearer.length >= 16) return bearer;
  }
  const cookies = parseCookies(req.headers.cookie);
  return cookies[SESSION_COOKIE] || null;
}

function isSecureRequest(req: Request): boolean {
  return Boolean(req.secure || req.headers['x-forwarded-proto'] === 'https');
}

function setSessionCookie(req: Request, res: Response, token: string): void {
  const attrs = isSecureRequest(req)
    ? 'HttpOnly; Secure; SameSite=None; Partitioned'
    : 'HttpOnly; SameSite=Lax';
  res.setHeader(
    'Set-Cookie',
    `${SESSION_COOKIE}=${encodeURIComponent(token)}; Path=/; ${attrs}; Max-Age=${Math.floor(SESSION_TTL_MS / 1000)}`
  );
}

function clearSessionCookie(req: Request, res: Response): void {
  const attrs = isSecureRequest(req)
    ? 'HttpOnly; Secure; SameSite=None; Partitioned'
    : 'HttpOnly; SameSite=Lax';
  res.setHeader('Set-Cookie', `${SESSION_COOKIE}=; Path=/; ${attrs}; Max-Age=0`);
}

function createSession(userId: string): string {
  const token = crypto.randomBytes(32).toString('base64url');
  const record: SessionRecord = {
    tokenHash: hashToken(token),
    userId,
    createdAt: new Date().toISOString(),
    expiresAt: Date.now() + SESSION_TTL_MS,
  };
  db.sessions.push(record);
  if (db.sessions.length > 100) {
    db.sessions = db.sessions.slice(-100);
  }
  saveDb(db);
  return token;
}

type AuthedRequest = Request & { currentUser?: UserRecord; currentTokenHash?: string };

function verifySameOriginForCookieMutation(req: Request): boolean {
  if (typeof req.headers.authorization === 'string' && req.headers.authorization.startsWith('Bearer ')) {
    return true;
  }
  if (req.headers['x-requested-with'] === 'aastra') {
    return true;
  }
  const origin = req.headers.origin;
  const host = String(req.headers['x-forwarded-host'] || req.headers.host || '');
  if (!origin || !host) return false;
  try {
    return new URL(origin).host === host;
  } catch {
    return false;
  }
}

/**
 * Auth guard middleware attached to all private workspace endpoints.
 * Ensures every downstream query strictly filters by `req.currentUser.id`.
 */
function requireAuth(req: AuthedRequest, res: Response, next: NextFunction): void {
  const token = getRequestToken(req);
  if (!token) {
    res.status(401).json({ error: 'Please sign in to continue.' });
    return;
  }
  const tHash = hashToken(token);
  const session = db.sessions.find((s) => s.tokenHash === tHash && s.expiresAt > Date.now());
  if (!session) {
    res.status(401).json({ error: 'Your session expired. Please sign in again.' });
    return;
  }
  const user = db.users.find((u) => u.id === session.userId);
  if (!user) {
    res.status(401).json({ error: 'Account not found. Please sign in again.' });
    return;
  }
  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(req.method) && !verifySameOriginForCookieMutation(req)) {
    res.status(403).json({ error: 'Request origin verification failed.' });
    return;
  }
  // Announce committed changes to other open workspaces for this owner.
  if (['POST', 'PATCH', 'DELETE'].includes(req.method) && !/\/(chat|upload|cancel)$/.test(req.originalUrl)) {
    res.once('finish', () => {
      if (res.statusCode >= 300) return;
      notifyWorkspaceRefresh(user.id);
    });
  }
  req.currentUser = user;
  req.currentTokenHash = tHash;
  next();
}

// In-memory auth rate limit (25 attempts/min per IP).
// TODO (Backend): Swap for Redis-backed rate limiting in multi-instance production.
const authAttempts = new Map<string, { count: number; resetAt: number }>();
function checkAuthRateLimit(ip: string): boolean {
  const now = Date.now();
  const entry = authAttempts.get(ip);
  if (!entry || entry.resetAt < now) {
    authAttempts.set(ip, { count: 1, resetAt: now + 60_000 });
    return true;
  }
  if (entry.count >= 25) return false;
  entry.count += 1;
  return true;
}

const app = express();
app.set('trust proxy', true);

const streams = new Map<string, Set<Response>>();
function notifyWorkspaceRefresh(uid: string): void {
  for (const stream of streams.get(uid) ?? []) {
    stream.write('data: refresh\n\n');
  }
}

app.get('/api/workspace/events', requireAuth, (req: AuthedRequest, res) => {
  const uid = req.currentUser!.id;
  const group = streams.get(uid) ?? new Set<Response>();
  group.add(res);
  streams.set(uid, group);
  res.set({ 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no' });
  res.flushHeaders();
  const keepAlive = setInterval(() => res.write(': ping\n\n'), 25000);
  res.on('close', () => {
    clearInterval(keepAlive);
    group.delete(res);
    if (!group.size) streams.delete(uid);
  });
});

// Seed a default local demo account (`demo` / `aastra123`) if no accounts exist yet.
if (db.users.length === 0) {
  const demoSalt = crypto.randomBytes(16).toString('hex');
  const demoNow = new Date().toISOString();
  db.users.push({
    id: safeId('biz'),
    username: 'demo',
    isDemo: true,
    passwordSalt: demoSalt,
    passwordHash: hashPassword('aastra123', demoSalt),
    businessName: 'Himalayan Factory Operations',
    ownerName: 'AASTRA Demo Owner',
    businessType: 'Wholesale Distributor',
    email: 'demo@aastra.local',
    createdAt: demoNow,
    updatedAt: demoNow,
  });
  saveDb(db);
}

// ============================================================================
// PYTHON AASTRA BACKEND REVERSE PROXY (`/api/aastra/*` -> `AASTRA_BACKEND_URL/*`)
// Registered BEFORE express.json() so multipart bill uploads stream cleanly.
// ============================================================================
const demoId = db.users.find(u => u.isDemo || (u.username === 'demo' && u.email === 'demo@aastra.local'))?.id;

function backendFetch(uid: string, url: string, options: RequestInit = {}) {
  const headers = new Headers(options.headers);
  if (uid !== demoId) headers.set('x-aastra-workspace', hashToken(uid));
  return fetch(url, { ...options, headers });
}

app.use('/api/aastra', requireAuth, async (req: AuthedRequest, res: Response) => {
  const targetPath = req.originalUrl.replace(/^\/api\/aastra/, '') || '/';
  const uid = req.currentUser!.id;
  if (!/^\/api\/(?:chat|bills\/upload|actions\/\d+\/(?:confirm|cancel|undo)|demo\/reset)$/.test(targetPath)
      || (targetPath === '/api/demo/reset' && uid !== demoId)) {
    res.status(403).json({error: 'Unsupported workspace action.'});
    return;
  }
  const targetUrl = `${AASTRA_BACKEND_URL}${targetPath}`;
  try {
    const forwardHeaders: Record<string, string> = {};
    if (typeof req.headers['content-type'] === 'string') {
      forwardHeaders['content-type'] = req.headers['content-type'];
    }
    if (typeof req.headers.accept === 'string') {
      forwardHeaders.accept = req.headers.accept;
    }

    let bodyBuffer: Buffer | undefined;
    if (!['GET', 'HEAD'].includes(req.method.toUpperCase())) {
      const chunks: Buffer[] = [];
      let size = 0;
      for await (const chunk of req) {
        size += chunk.length;
        if (size > 12 * 1024 * 1024) {
          res.status(413).json({error: 'Upload exceeds 12 MB.'});
          return;
        }
        chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
      }
      if (chunks.length > 0) {
        bodyBuffer = Buffer.concat(chunks);
      }
    }

    const upstream = await backendFetch(uid, targetUrl, {
      method: req.method,
      headers: forwardHeaders,
      body: bodyBuffer ? new Uint8Array(bodyBuffer) : undefined,
    });

    const contentType = upstream.headers.get('content-type') || 'application/json';
    const responseBuffer = Buffer.from(await upstream.arrayBuffer());
    res.status(upstream.status).setHeader('content-type', contentType).send(responseBuffer);
  } catch {
    res.status(502).json({
      error: 'aastra_backend_unreachable',
      detail: 'AASTRA Python backend is not reachable on ' + AASTRA_BACKEND_URL,
      hud_state: 'alert',
      tts_text: 'AASTRA backend is currently offline. Please start the Python server.',
    });
  }
});

app.use(express.json({ limit: '256kb' }));

// ============================================================================
// AUTH ROUTES
// ============================================================================

/** Register a new business account using username + password (email optional). */
app.post('/api/auth/register', (req: Request, res: Response) => {
  if (!checkAuthRateLimit(req.ip || 'unknown')) {
    res.status(429).json({ error: 'Too many attempts. Please wait a minute and try again.' });
    return;
  }
  const username = normalizeUsername(req.body?.username);
  const password = typeof req.body?.password === 'string' ? req.body.password : '';
  const ownerName = clampText(req.body?.ownerName, 80);
  const businessName = clampText(req.body?.businessName, 100);
  const businessTypeRaw = clampText(req.body?.businessType, 40);
  const businessType = VALID_BUSINESS_TYPES.has(businessTypeRaw) ? businessTypeRaw : 'Retail Shop';
  const email = clampText(req.body?.email, 160).toLowerCase();

  if (!USERNAME_RE.test(username)) {
    res.status(400).json({ error: 'Username must be 3–32 characters using letters, numbers, ".", "_", or "-".' });
    return;
  }
  if (password.length < 6 || password.length > 128) {
    res.status(400).json({ error: 'Password must be between 6 and 128 characters.' });
    return;
  }
  if (ownerName.length < 2) {
    res.status(400).json({ error: 'Enter the owner name (at least 2 characters).' });
    return;
  }
  if (businessName.length < 2) {
    res.status(400).json({ error: 'Enter your business name (at least 2 characters).' });
    return;
  }
  if (email && !EMAIL_RE.test(email)) {
    res.status(400).json({ error: 'Enter a valid email or leave the field blank.' });
    return;
  }
  if (db.users.some((u) => u.username === username)) {
    res.status(409).json({ error: 'That username is already taken. Try another or sign in.' });
    return;
  }

  const salt = crypto.randomBytes(16).toString('hex');
  const nowIso = new Date().toISOString();
  const user: UserRecord = {
    id: safeId('biz'),
    username,
    passwordSalt: salt,
    passwordHash: hashPassword(password, salt),
    businessName,
    ownerName,
    businessType,
    email,
    createdAt: nowIso,
    updatedAt: nowIso,
  };
  db.users.push(user);
  saveDb(db);

  const token = createSession(user.id);
  setSessionCookie(req, res, token);
  res.status(201).json({ token, profile: toPublicProfile(user) });
});

/** Sign in with username (or optional email) + password. */
app.post('/api/auth/login', (req: Request, res: Response) => {
  if (!checkAuthRateLimit(req.ip || 'unknown')) {
    res.status(429).json({ error: 'Too many attempts. Please wait a minute and try again.' });
    return;
  }
  const username = normalizeUsername(req.body?.username);
  const password = typeof req.body?.password === 'string' ? req.body.password : '';
  if (!username || !password) {
    res.status(400).json({ error: 'Enter both your username and password.' });
    return;
  }
  const user = db.users.find((u) => u.username === username || (u.email && u.email === username));
  if (!user || !verifyPassword(password, user.passwordSalt, user.passwordHash)) {
    res.status(401).json({ error: 'Incorrect username or password.' });
    return;
  }
  const token = createSession(user.id);
  setSessionCookie(req, res, token);
  res.json({ token, profile: toPublicProfile(user) });
});

/** Revoke active session token and clear cookie. */
app.post('/api/auth/logout', (req: AuthedRequest, res: Response) => {
  const token = getRequestToken(req);
  if (token) {
    const tHash = hashToken(token);
    db.sessions = db.sessions.filter((s) => s.tokenHash !== tHash);
    saveDb(db);
  }
  clearSessionCookie(req, res);
  res.json({ ok: true });
});

/**
 * Check active session without triggering 401 console noise on initial boot.
 * Returns `{ profile: null }` when unauthenticated.
 */
app.get('/api/auth/me', (req: Request, res: Response) => {
  const token = getRequestToken(req);
  if (!token) {
    res.json({ profile: null });
    return;
  }
  const tHash = hashToken(token);
  const session = db.sessions.find((s) => s.tokenHash === tHash && s.expiresAt > Date.now());
  if (!session) {
    res.json({ profile: null });
    return;
  }
  const user = db.users.find((u) => u.id === session.userId);
  res.json({ profile: user ? toPublicProfile(user) : null });
});

// ============================================================================
// BUSINESS PROFILE
// ============================================================================

app.patch('/api/profile', requireAuth, (req: AuthedRequest, res: Response) => {
  const user = req.currentUser!;
  const username = normalizeUsername(req.body?.username ?? user.username);
  const businessName = clampText(req.body?.businessName ?? user.businessName, 100);
  const ownerName = clampText(req.body?.ownerName ?? user.ownerName, 80);
  const businessTypeRaw = clampText(req.body?.businessType ?? user.businessType, 40);
  const businessType = VALID_BUSINESS_TYPES.has(businessTypeRaw) ? businessTypeRaw : user.businessType;

  if (!USERNAME_RE.test(username)) {
    res.status(400).json({ error: 'Username must be 3–32 characters using letters, numbers, ".", "_", or "-".' });
    return;
  }
  if (db.users.some((u) => u.id !== user.id && u.username === username)) {
    res.status(409).json({ error: 'That username is already used by another account.' });
    return;
  }
  if (businessName.length < 2 || ownerName.length < 2) {
    res.status(400).json({ error: 'Business name and owner name must be at least 2 characters.' });
    return;
  }

  user.username = username;
  user.businessName = businessName;
  user.ownerName = ownerName;
  user.businessType = businessType;
  user.updatedAt = new Date().toISOString();
  saveDb(db);

  res.json({ profile: toPublicProfile(user) });
});

// ============================================================================
// WORKSPACE SNAPSHOT (Ledger + Inventory + Parties)
// ============================================================================

/**
 * Fetch live workspace data from the Python AASTRA backend (SQLite) and map it
 * into the website's inventory, ledger, parties, and live intelligence structure.
 */
async function fetchLiveAastraWorkspace(uid: string) {
  const [healthRes, invRes, txRes, custRes, alertsRes, pulseRes, loanRes] = await Promise.all([
    backendFetch(uid, `${AASTRA_BACKEND_URL}/health`),
    backendFetch(uid, `${AASTRA_BACKEND_URL}/api/inventory`),
    backendFetch(uid, `${AASTRA_BACKEND_URL}/api/transactions`),
    backendFetch(uid, `${AASTRA_BACKEND_URL}/api/customers`),
    backendFetch(uid, `${AASTRA_BACKEND_URL}/api/alerts`),
    backendFetch(uid, `${AASTRA_BACKEND_URL}/api/suggestions`),
    backendFetch(uid, `${AASTRA_BACKEND_URL}/api/finance/loan-readiness`),
  ]);

  if (!healthRes.ok || !invRes.ok || !txRes.ok || !custRes.ok) {
    throw new Error('AASTRA backend returned non-OK status');
  }

  const health = (await healthRes.json()) as Record<string, unknown>;
  const invData = (await invRes.json()) as {
    summary: Record<string, unknown>;
    categories: Array<{
      items: Array<{
        id: number;
        sku: string;
        name: string;
        category: string;
        quantity: number;
        unit_cost: number;
        unit: string;
        reorder_threshold: number;
        selling_price: number;
        supplier_name: string;
        supplier_contact: string;
      }>;
    }>;
  };
  const txData = (await txRes.json()) as {
    summary?: Record<string, unknown>;
    transactions: Array<{
      id: number;
      type: string;
      vendor_or_customer: string;
      payment_status: string;
      total_amount: number;
      cost_of_goods_sold?: number;
      bill_number: string | null;
      bill_date: string | null;
      audit_status: string;
      audit_notes: string;
      customer_id: number | null;
      paid_amount: number;
      items: Array<{ name: string; quantity: number; unit_price: number; unit_cost?: number; total: number }>;
      created_at: string;
    }>;
  };
  const custData = (await custRes.json()) as {
    summary: Record<string, unknown>;
    customers: BackendCustomerSummary[];
  };
  const alertsData = alertsRes.ok ? ((await alertsRes.json()) as Record<string, unknown>) : null;
  const pulseData = pulseRes.ok ? ((await pulseRes.json()) as Record<string, unknown>) : null;
  const loanData = loanRes.ok ? ((await loanRes.json()) as Record<string, unknown>) : null;

  const flatItems = invData.categories.flatMap((cat) => cat.items);
  const inventory: InventoryRecord[] = flatItems.map((item) => mapBackendInventoryItem(uid, item));

  const mapTxCategory = (txType: string, auditNotes: string): string => {
    if (auditNotes.startsWith('[Sales Return]')) return 'Sales Return';
    if (auditNotes.startsWith('[Purchase Return]')) return 'Purchase Return';
    if (auditNotes.startsWith('[Other Income]')) return 'Other Income';
    if (txType === 'sale') return 'Sale';
    if (txType === 'purchase') return 'Purchase';
    if (txType === 'expense') return 'Expense';
    return 'Other Income';
  };

  const ledger: LedgerRecord[] = txData.transactions.map((tx) => {
    const firstItem = tx.items[0]
      ? tx.items[0].quantity === 1
        ? tx.items[0].name
        : `${tx.items[0].quantity} × ${tx.items[0].name}`
      : tx.type === 'customer_payment' ? 'Balance payment' : tx.audit_notes || tx.type;
    const statusTag =
      tx.audit_status === 'flagged'
        ? ' [Flagged Bill]'
        : tx.payment_status === 'udharo'
          ? ' [Credit / Balance Due]'
          : tx.payment_status === 'partial'
            ? ' [Partial Credit]'
            : '';
    const refTag = tx.bill_number ? ` (${tx.bill_number})` : '';
    const inferredSource = tx.audit_notes.includes('(Source: Manual)')
      ? 'Manual'
      : tx.audit_notes.includes('(Source: Voice)')
        ? 'Voice'
        : tx.audit_notes.includes('(Source: Invoice OCR)') || (tx.type === 'purchase' && tx.bill_number)
          ? 'Invoice OCR'
          : 'AASTRA';
    return {
      id: `aastra-tx-${tx.id}`,
      ownerId: uid,
      date: tx.bill_date || new Date(tx.created_at).toLocaleDateString('sv-SE', { timeZone: 'Asia/Kathmandu' }),
      description: `${firstItem}${refTag}${statusTag}`,
      category: mapTxCategory(tx.type, tx.audit_notes || ''),
      amount: tx.total_amount,
      cogs: tx.cost_of_goods_sold ?? 0,
      paidAmount: tx.paid_amount,
      items: tx.items,
      isPayment: tx.type === 'customer_payment' && !tx.audit_notes.startsWith('['),
      customerId: tx.customer_id ? `aastra-cust-${tx.customer_id}` : undefined,
      source: inferredSource,
      partyName: tx.vendor_or_customer,
      createdAt: Date.parse(tx.created_at) || Date.now(),
    };
  });

  const parties: PartyRecord[] = custData.customers.map((c) => mapBackendParty(uid, c));

  return {
    inventory,
    ledger,
    parties,
    aastra: {
      connected: true,
      demo: uid === demoId,
      health,
      alerts: alertsData,
      suggestions: pulseData,
      loanReadiness: loanData,
      financialSummary: txData.summary ?? null,
      customersSummary: custData.summary,
    },
  };
}

/**
 * Returns all records scoped to the logged-in business owner, backed live by the
 * Python AASTRA SQLite backend whenever it is running.
 */
app.get('/api/workspace', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  try {
    const live = await fetchLiveAastraWorkspace(uid);
    res.json(live);
    return;
  } catch {
    res.status(503).json({error: 'Live workspace unavailable. Check the Python backend and refresh.'});
  }
});

function mapLedgerCategoryToAastraType(category: string): 'sale' | 'purchase' | 'expense' | 'customer_payment' {
  if (category === 'Sale') return 'sale';
  if (category === 'Purchase') return 'purchase';
  if (category === 'Sales Return' || category === 'Expense') return 'expense';
  return 'customer_payment'; // Purchase Return / Other Income
}

app.post('/api/ledger', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const description = clampText(req.body?.description, 200);
  const category = clampText(req.body?.category, 40);
  const amount = clampNumber(req.body?.amount, 0.01, 100_000_000);
  const sourceRaw = clampText(req.body?.source, 30);
  const source = VALID_SOURCES.has(sourceRaw) ? sourceRaw : 'Manual';
  const partyName = clampText(req.body?.partyName, 80);
  const dateLabel =
    clampText(req.body?.date, 30) ||
    new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Kathmandu' });

  if (description.length < 2) {
    res.status(400).json({ error: 'Enter a description (at least 2 characters).' });
    return;
  }
  if (!VALID_LEDGER_CATEGORIES.has(category)) {
    res.status(400).json({ error: 'Choose a valid accounting category.' });
    return;
  }
  if (amount === null) {
    res.status(400).json({ error: 'Enter a positive amount.' });
    return;
  }

  try {
    const aastraType = mapLedgerCategoryToAastraType(category);
    const upstream = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/transactions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        type: aastraType,
        vendor_or_customer: partyName || (aastraType === 'sale' ? 'Walk-in Customer' : 'Direct Vendor'),
        description,
        amount,
        inventory_id: req.body?.inventoryId?.replace(/^aastra-inv-/, ''),
        quantity: req.body?.quantity ?? 1,
        payment_status: req.body?.paymentStatus || 'paid',
        paid_amount: req.body?.paidAmount,
        bill_date: /^\d{4}-\d{2}-\d{2}$/.test(dateLabel)
          ? dateLabel
          : new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Kathmandu' }),
        category_label: category,
        source,
      }),
    });
    if (upstream.ok) {
      const tx = (await upstream.json()) as {
        id: number;
        vendor_or_customer: string;
        total_amount: number;
        bill_date: string | null;
        created_at: string;
      };
      const entry: LedgerRecord = {
        id: `aastra-tx-${tx.id}`,
        ownerId: uid,
        date: tx.bill_date || new Date(tx.created_at).toLocaleDateString('sv-SE', { timeZone: 'Asia/Kathmandu' }),
        description,
        category,
        amount: tx.total_amount,
        source,
        partyName: tx.vendor_or_customer,
        createdAt: Date.parse(tx.created_at) || Date.now(),
      };
      res.status(201).json({ entry, party: null });
      return;
    }
    const failure = await upstream.json().catch(() => ({})) as {detail?: string};
    res.status(upstream.status).json({error: failure.detail || 'Check the entry and try again.'});
  } catch {
    res.status(502).json({error: 'Cannot reach the live workspace. Refresh before retrying.'});
  }
});

app.delete('/api/ledger/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const id = String(req.params.id || '');
  if (id.startsWith('aastra-tx-')) {
    const numId = Number.parseInt(id.slice('aastra-tx-'.length), 10);
    if (!Number.isFinite(numId)) {
      res.status(400).json({ error: 'Invalid transaction ID.' });
      return;
    }
    try {
      const upstream = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/transactions/${numId}`, {
        method: 'DELETE',
      });
      if (!upstream.ok) {
        const err = (await upstream.json().catch(() => ({}))) as { detail?: string };
        res.status(upstream.status).json({ error: err.detail || 'Could not delete entry.' });
        return;
      }
      res.json({ ok: true });
      return;
    } catch {
      res.status(502).json({ error: 'AASTRA backend is unreachable.' });
      return;
    }
  }

  res.status(404).json({ error: 'Unknown record. Refresh the workspace.' });
});

// ============================================================================
// PARTIES (UNIFIED SQLITE CUSTOMERS, RETAILERS & FAVOURITES)
// ============================================================================

function parseCustomerNumericId(id: string): number | null {
  if (!id.startsWith('aastra-cust-')) return null;
  const numId = Number.parseInt(id.slice('aastra-cust-'.length), 10);
  return Number.isFinite(numId) ? numId : null;
}

/** Create or update a Customer or Retailer contact solely in SQLite. */
app.post('/api/parties', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const name = clampText(req.body?.name, 80);
  const roleRaw = clampText(req.body?.role, 20);
  const role: 'Customer' | 'Retailer' = VALID_PARTY_ROLES.has(roleRaw)
    ? (roleRaw as 'Customer' | 'Retailer')
    : 'Customer';
  const phone = clampText(req.body?.phone, 24);
  const email = clampText(req.body?.email, 160).toLowerCase();
  const address = clampText(req.body?.address, 160);
  const note = clampText(req.body?.note, 160);
  const isFavorite = Boolean(req.body?.isFavorite);

  if (name.length < 2) {
    res.status(400).json({ error: 'Enter a customer or retailer name.' });
    return;
  }
  if (email && !EMAIL_RE.test(email)) {
    res.status(400).json({ error: 'Enter a valid email or leave the field blank.' });
    return;
  }

  try {
    const upstream = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/customers`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name,
        phone,
        email,
        address,
        notes: note,
        party_type: role === 'Retailer' ? 'retailer' : 'customer',
        is_favorite: isFavorite,
      }),
    });
    if (upstream.ok) {
      const cust = (await upstream.json()) as BackendCustomerSummary;
      res.status(201).json({ party: mapBackendParty(uid, cust) });
      return;
    }
    const err = (await upstream.json().catch(() => ({}))) as { detail?: string };
    res.status(upstream.status).json({ error: err.detail || 'Check customer details.' });
  } catch {
    res.status(502).json({ error: 'Cannot reach the live workspace.' });
  }
});

interface BackendPartyDetailPayload {
  customer: BackendCustomerSummary;
  total_bought: number;
  total_paid: number;
  balance_due: number;
  order_count: number;
  purchase_history: unknown[];
  payment_history: unknown[];
  ledger: unknown[];
}

function mapBackendPartyDetail(uid: string, detail: BackendPartyDetailPayload) {
  return {
    party: mapBackendParty(uid, detail.customer),
    totalBought: detail.total_bought,
    totalPaid: detail.total_paid,
    balanceDue: detail.balance_due,
    orderCount: detail.order_count,
    purchaseHistory: detail.purchase_history,
    paymentHistory: detail.payment_history,
    ledger: detail.ledger,
  };
}

/** Fetch full live Customer Space detail from SQLite. */
app.get('/api/parties/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const numId = parseCustomerNumericId(String(req.params.id || ''));
  if (numId === null) {
    res.status(404).json({ error: 'Contact not found.' });
    return;
  }
  try {
    const upstream = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/customers/${numId}`);
    if (!upstream.ok) {
      const err = (await upstream.json().catch(() => ({}))) as { detail?: string };
      res.status(upstream.status).json({ error: err.detail || 'Contact not found.' });
      return;
    }
    const detail = (await upstream.json()) as BackendPartyDetailPayload;
    res.json(mapBackendPartyDetail(uid, detail));
  } catch {
    res.status(502).json({ error: 'AASTRA backend is unreachable.' });
  }
});

/** Toggle favourite star or update customer/retailer details solely in SQLite. */
app.patch('/api/parties/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const numId = parseCustomerNumericId(String(req.params.id || ''));
  if (numId === null) {
    res.status(404).json({ error: 'Contact not found.' });
    return;
  }

  const patchBody: Record<string, unknown> = {};
  if (typeof req.body?.name === 'string') {
    const cleaned = clampText(req.body.name, 80);
    if (cleaned.length < 2) {
      res.status(400).json({ error: 'Name must be at least 2 characters.' });
      return;
    }
    patchBody.name = cleaned;
  }
  if (typeof req.body?.phone === 'string') patchBody.phone = clampText(req.body.phone, 24);
  if (typeof req.body?.email === 'string') {
    const email = clampText(req.body.email, 160).toLowerCase();
    if (email && !EMAIL_RE.test(email)) {
      res.status(400).json({ error: 'Enter a valid email or leave the field blank.' });
      return;
    }
    patchBody.email = email;
  }
  if (typeof req.body?.address === 'string') patchBody.address = clampText(req.body.address, 160);
  if (typeof req.body?.note === 'string') patchBody.notes = clampText(req.body.note, 160);
  if (typeof req.body?.role === 'string' && VALID_PARTY_ROLES.has(req.body.role)) {
    patchBody.party_type = req.body.role === 'Retailer' ? 'retailer' : 'customer';
  }
  if (typeof req.body?.isFavorite === 'boolean') {
    patchBody.is_favorite = req.body.isFavorite;
  }

  if (Object.keys(patchBody).length === 0) {
    res.status(400).json({ error: 'Provide at least one field to update.' });
    return;
  }

  try {
    const updRes = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/customers/${numId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patchBody),
    });
    if (!updRes.ok) {
      const err = (await updRes.json().catch(() => ({}))) as { detail?: string };
      res.status(updRes.status).json({ error: err.detail || 'Could not update contact.' });
      return;
    }
    const cust = (await updRes.json()) as BackendCustomerSummary;
    res.json({ party: mapBackendParty(uid, cust) });
  } catch {
    res.status(502).json({ error: 'AASTRA backend is unreachable.' });
  }
});

/** Record an inline payment inside a Customer Space directly in SQLite. */
app.post('/api/parties/:id/payments', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const numId = parseCustomerNumericId(String(req.params.id || ''));
  if (numId === null) {
    res.status(404).json({ error: 'Contact not found.' });
    return;
  }
  const amount = clampNumber(req.body?.amount, 0.01, 100_000_000);
  const notes = clampText(req.body?.notes, 160);
  if (amount === null) {
    res.status(400).json({ error: 'Enter a positive payment amount.' });
    return;
  }

  try {
    const upstream = await backendFetch(
      uid,
      `${AASTRA_BACKEND_URL}/api/customers/${numId}/payments`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ amount, notes }),
      }
    );
    if (!upstream.ok) {
      const err = (await upstream.json().catch(() => ({}))) as { detail?: string };
      res.status(upstream.status).json({ error: err.detail || 'Could not record payment.' });
      return;
    }
    const detail = (await upstream.json()) as BackendPartyDetailPayload;
    res.status(201).json(mapBackendPartyDetail(uid, detail));
  } catch {
    res.status(502).json({ error: 'AASTRA backend is unreachable.' });
  }
});

app.delete('/api/parties/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const numId = parseCustomerNumericId(String(req.params.id || ''));
  if (numId === null) {
    res.status(404).json({ error: 'Contact not found.' });
    return;
  }

  try {
    const upstream = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/customers/${numId}`, {
      method: 'DELETE',
    });
    if (!upstream.ok) {
      const err = (await upstream.json().catch(() => ({}))) as { detail?: string };
      res.status(upstream.status).json({ error: err.detail || 'Could not delete contact.' });
      return;
    }
    res.json({ ok: true });
  } catch {
    res.status(502).json({ error: 'AASTRA backend is unreachable.' });
  }
});

interface BackendInventoryItem {
  id: number;
  sku: string;
  name: string;
  category: string;
  quantity: number;
  unit_cost: number;
  unit: string;
  reorder_threshold: number;
  selling_price: number;
  supplier_name: string;
}

function mapBackendInventoryItem(uid: string, item: BackendInventoryItem): InventoryRecord {
  return {
    id: `aastra-inv-${item.id}`,
    ownerId: uid,
    sku: item.sku,
    name: item.name,
    category: item.category,
    stock: item.quantity,
    unit: item.unit,
    unitCost: item.unit_cost,
    reorderAt: item.reorder_threshold,
    unitPrice: item.selling_price,
    supplier: item.supplier_name,
  };
}

// ============================================================================
// INVENTORY CRUD (Writes directly to Python SQLite when AASTRA is connected)
// ============================================================================

app.post('/api/inventory', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const name = clampText(req.body?.name, 120);
  const rawSku = clampText(req.body?.sku, 32)
    .toUpperCase()
    .replace(/\s+/g, '-')
    .replace(/[^A-Z0-9_-]/g, '');
  if (req.body?.sku && !SKU_RE.test(rawSku)) {
    res.status(400).json({error: 'Use 2–32 letters, numbers, dashes or underscores for the SKU.'});
    return;
  }
  const category = clampText(req.body?.category, 50) || 'General';
  const unit = clampText(req.body?.unit, 24) || 'units';
  const supplier = clampText(req.body?.supplier, 100) || 'Local Supplier';
  const stock = clampNumber(req.body?.stock ?? 0, 0, 1_000_000);
  const reorderAt = clampNumber(req.body?.reorderAt ?? 5, 0, 1_000_000);
  const unitCost = clampNumber(req.body?.unitCost ?? 0, 0, 100_000_000);
  const unitPrice = clampNumber(req.body?.unitPrice ?? 0, 0, 100_000_000);

  if (name.length < 2) {
    res.status(400).json({ error: 'Enter an item name (at least 2 characters).' });
    return;
  }
  if (stock === null || reorderAt === null || unitCost === null || unitPrice === null) {
    res.status(400).json({ error: 'Enter valid non-negative quantity, cost, price, and reorder values.' });
    return;
  }

  try {
    const upstream = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/inventory`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name,
        sku: rawSku || '',
        category,
        quantity: stock,
        unit,
        unit_cost: unitCost,
        reorder_threshold: reorderAt,
        selling_price: unitPrice,
        supplier_name: supplier,
      }),
    });
    if (upstream.ok) {
      const created = (await upstream.json()) as BackendInventoryItem;
      res.status(201).json({ item: mapBackendInventoryItem(uid, created) });
      return;
    }
    const failure = await upstream.json().catch(() => ({})) as {detail?: string};
    res.status(upstream.status).json({error: failure.detail || 'Check the entry and try again.'});
  } catch {
    res.status(502).json({error: 'Cannot reach the live workspace. Refresh before retrying.'});
  }
});

app.patch('/api/inventory/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const id = String(req.params.id || '');
  const body = req.body ?? {};
  const payload: Record<string, unknown> = {};

  if (body.name !== undefined) {
    const name = clampText(body.name, 120);
    if (name.length < 2) {
      res.status(400).json({ error: 'Item name must be at least 2 characters.' });
      return;
    }
    payload.name = name;
  }
  if (body.sku !== undefined) {
    const sku = clampText(body.sku, 32)
      .toUpperCase()
      .replace(/\s+/g, '-')
      .replace(/[^A-Z0-9_-]/g, '');
    if (!SKU_RE.test(sku)) {
      res.status(400).json({ error: 'Use 2–32 letters, numbers, dashes or underscores for the SKU.' });
      return;
    }
    payload.sku = sku;
  }
  if (body.category !== undefined) {
    const category = clampText(body.category, 50);
    if (!category) {
      res.status(400).json({ error: 'Category cannot be blank.' });
      return;
    }
    payload.category = category;
  }
  if (body.unit !== undefined) {
    const unit = clampText(body.unit, 24);
    if (!unit) {
      res.status(400).json({ error: 'Unit cannot be blank.' });
      return;
    }
    payload.unit = unit;
  }
  if (body.stock !== undefined) {
    const stock = clampNumber(body.stock, 0, 1_000_000);
    if (stock === null) {
      res.status(400).json({ error: 'Stock must be a non-negative number.' });
      return;
    }
    payload.quantity = stock;
  }
  if (body.expectedStock !== undefined) {
    const expected = clampNumber(body.expectedStock, 0, 1_000_000);
    if (expected === null) {
      res.status(400).json({ error: 'Expected stock must be a non-negative number.' });
      return;
    }
    payload.expected_quantity = expected;
  }
  if (body.unitCost !== undefined) {
    const unitCost = clampNumber(body.unitCost, 0, 100_000_000);
    if (unitCost === null) {
      res.status(400).json({ error: 'Unit cost must be a non-negative number.' });
      return;
    }
    payload.unit_cost = unitCost;
  }
  if (body.unitPrice !== undefined) {
    const unitPrice = clampNumber(body.unitPrice, 0, 100_000_000);
    if (unitPrice === null) {
      res.status(400).json({ error: 'Selling price must be a non-negative number.' });
      return;
    }
    payload.selling_price = unitPrice;
  }
  if (body.reorderAt !== undefined) {
    const reorderAt = clampNumber(body.reorderAt, 0, 1_000_000);
    if (reorderAt === null) {
      res.status(400).json({ error: 'Reorder threshold must be a non-negative number.' });
      return;
    }
    payload.reorder_threshold = reorderAt;
  }
  if (body.supplier !== undefined) {
    const supplier = clampText(body.supplier, 100);
    if (supplier) payload.supplier_name = supplier;
  }

  if (Object.keys(payload).length === 0) {
    res.status(400).json({ error: 'Provide at least one field to update.' });
    return;
  }

  if (id.startsWith('aastra-inv-')) {
    const numId = Number.parseInt(id.slice('aastra-inv-'.length), 10);
    try {
      const upstream = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/inventory/${numId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!upstream.ok) {
        const err = (await upstream.json().catch(() => ({}))) as { detail?: string };
        res.status(upstream.status).json({ error: err.detail || 'Could not update inventory item.' });
        return;
      }
      const updated = (await upstream.json()) as BackendInventoryItem;
      res.json({ item: mapBackendInventoryItem(uid, updated) });
      return;
    } catch {
      res.status(502).json({ error: 'AASTRA backend is unreachable.' });
      return;
    }
  }

  res.status(404).json({ error: 'Unknown record. Refresh the workspace.' });
});

app.delete('/api/inventory/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const id = String(req.params.id || '');

  if (id.startsWith('aastra-inv-')) {
    const numId = Number.parseInt(id.slice('aastra-inv-'.length), 10);
    try {
      const upstream = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/inventory/${numId}`, {
        method: 'DELETE',
      });
      if (!upstream.ok) {
        const err = (await upstream.json().catch(() => ({}))) as { detail?: string };
        res.status(upstream.status).json({ error: err.detail || 'Could not delete item.' });
        return;
      }
      res.json({ ok: true });
      return;
    } catch {
      res.status(502).json({ error: 'AASTRA backend is unreachable.' });
      return;
    }
  }

  res.status(404).json({ error: 'Unknown record. Refresh the workspace.' });
});

// ============================================================================
// PYTHON VOICE ENGINE SQLITE ADAPTER (`/api/voice/store/*`)
// ============================================================================
// Drishyan's voice agent tools (`backend/workspace_tools.py`) call these 8
// localhost-only endpoints. Every read/write forwards to FastAPI SQLite
// (`AASTRA_BACKEND_URL` on 127.0.0.1:8000) and pushes live SSE refreshes to
// open workspaces so voice, text, and OCR share a single source of truth.

function isLoopbackAddress(addr: string | undefined): boolean {
  if (!addr) return false;
  return addr === '127.0.0.1' || addr === '::1' || addr === '::ffff:127.0.0.1';
}

function localToolOwner(req: Request, res: Response): string | null {
  if (!isLoopbackAddress(req.socket.remoteAddress)) {
    res.status(403).json({ error: 'Local tool endpoint is restricted to localhost.' });
    return null;
  }
  const rawOwner = req.query.owner_id ?? req.body?.owner_id;
  const ownerId = clampText(rawOwner, 80);
  if (!ownerId || !db.users.some((u) => u.id === ownerId)) {
    res.status(400).json({ error: 'A valid owner_id is required.' });
    return null;
  }
  return ownerId;
}

const VOICE_QTY_UNIT_WORDS =
  'packets?|packs?|units?|boxes?|kgs?|kilograms?|grams?|gms?|g|litres?|liters?|ltrs?|bags?|jars?|bottles?|tins?|cartons?|sacks?|pieces?|pcs?|dozens?';
const VOICE_UNIT_QTY_RE = new RegExp(`\\b(\\d+)\\s+(?:${VOICE_QTY_UNIT_WORDS})\\b`, 'i');
const VOICE_LEADING_QTY_RE = new RegExp(
  `^(?:\\d+(?:\\.\\d+)?\\s*(?:${VOICE_QTY_UNIT_WORDS})\\s*(?:of\\s+)?|\\d+(?:\\.\\d+)?\\s+of\\s+|\\d+\\s*[x×]\\s*)`,
  'i'
);

function parseVoicePurchaseUnits(description: string, rawUnits: unknown): number {
  const direct = clampNumber(rawUnits, 1, 1_000_000);
  if (direct !== null) return Math.round(direct);
  const unitMatch = description.match(VOICE_UNIT_QTY_RE);
  if (unitMatch) return Math.max(1, Number.parseInt(unitMatch[1], 10));
  const leadMatch = description.match(/^(\d+)\s+[A-Za-z\u0900-\u097F]/);
  if (leadMatch) return Math.max(1, Number.parseInt(leadMatch[1], 10));
  return 0;
}

function extractVoiceItemName(description: string): string {
  const cleaned = description
    .replace(/^(?:purchased?|bought|buy|restock(?:ed)?|ordered?|sold|sell)\s+/i, '')
    .replace(VOICE_LEADING_QTY_RE, '')
    .replace(/\s+(?:from|for|to|at|worth|of\s+rs\.?|rs\.?)\s+.*$/i, '')
    .trim();
  if (cleaned.length < 2) return '';
  return cleaned
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ');
}

function findMatchingInventoryItem(
  items: InventoryRecord[],
  needleRaw: string,
  skuRaw = ''
): InventoryRecord | undefined {
  const sku = skuRaw.trim().toLowerCase();
  if (sku) {
    const bySku = items.find((i) => i.sku.toLowerCase() === sku);
    if (bySku) return bySku;
  }
  const needle = needleRaw.trim().toLowerCase();
  if (!needle) return undefined;
  return (
    items.find((i) => i.sku.toLowerCase() === needle || i.name.toLowerCase() === needle) ||
    items.find((i) => i.name.toLowerCase().includes(needle) || needle.includes(i.name.toLowerCase()))
  );
}

app.get('/api/voice/store/summary', async (req: Request, res: Response) => {
  const uid = localToolOwner(req, res);
  if (!uid) return;
  try {
    const live = await fetchLiveAastraWorkspace(uid);
    const periodRaw = String(req.query.period || 'all').toLowerCase();
    const period = ['today', 'week', 'month', 'all'].includes(periodRaw) ? periodRaw : 'all';
    const now = Date.now();
    let fromMs = 0;
    if (period === 'today') {
      const d = new Date();
      d.setHours(0, 0, 0, 0);
      fromMs = d.getTime();
    } else if (period === 'week') {
      fromMs = now - 7 * 24 * 60 * 60 * 1000;
    } else if (period === 'month') {
      const d = new Date();
      d.setDate(1);
      d.setHours(0, 0, 0, 0);
      fromMs = d.getTime();
    }
    const entries = live.ledger.filter((r) => fromMs === 0 || r.createdAt >= fromMs);
    let grossSales = 0;
    let salesReturns = 0;
    let grossPurchases = 0;
    let purchaseReturns = 0;
    let expenses = 0;
    let otherIncome = 0;
    for (const row of entries) {
      if (row.isPayment) continue;
      switch (row.category) {
        case 'Sale':
          grossSales += row.amount;
          break;
        case 'Sales Return':
          salesReturns += row.amount;
          break;
        case 'Purchase':
          grossPurchases += row.amount;
          break;
        case 'Purchase Return':
          purchaseReturns += row.amount;
          break;
        case 'Expense':
          expenses += row.amount;
          break;
        case 'Other Income':
          otherIncome += row.amount;
          break;
      }
    }
    const netSales = grossSales - salesReturns;
    const netPurchases = grossPurchases - purchaseReturns;
    const totalInflow = grossSales + purchaseReturns + otherIncome;
    const totalOutflow = salesReturns + grossPurchases + expenses;
    const finSummary = live.aastra?.financialSummary as Record<string, unknown> | null | undefined;
    const custSummary = live.aastra?.customersSummary as Record<string, unknown> | undefined;
    res.json({
      period,
      grossSales,
      salesReturns,
      grossPurchases,
      purchaseReturns,
      expenses,
      otherIncome,
      netSales,
      netPurchases,
      totalInflow,
      totalOutflow,
      grossProfit: netSales - netPurchases,
      netCashFlow: totalInflow - totalOutflow,
      estimatedProfit:
        typeof finSummary?.estimated_profit_npr === 'number'
          ? finSummary.estimated_profit_npr
          : netSales - netPurchases,
      totalUdharoReceivable:
        typeof custSummary?.total_udharo_receivable_npr === 'number'
          ? custSummary.total_udharo_receivable_npr
          : 0,
      entryCount: entries.length,
      inventory_count: live.inventory.length,
      low_stock_count: live.inventory.filter((item) => item.stock <= item.reorderAt).length,
      customer_count: live.parties.filter((p) => p.role === 'Customer').length,
      retailer_count: live.parties.filter((p) => p.role === 'Retailer').length,
    });
  } catch {
    res.status(502).json({ error: 'SQLite workspace backend is unreachable.' });
  }
});

app.get('/api/voice/store/inventory', async (req: Request, res: Response) => {
  const uid = localToolOwner(req, res);
  if (!uid) return;
  try {
    const live = await fetchLiveAastraWorkspace(uid);
    const query = clampText(req.query.query, 80).toLowerCase();
    const lowOnly = String(req.query.low_stock_only || '') === '1';
    let items = live.inventory;
    if (lowOnly) items = items.filter((item) => item.stock <= item.reorderAt);
    if (query) {
      items = items.filter((item) =>
        [item.name, item.sku, item.category, item.supplier].some((value) =>
          String(value).toLowerCase().includes(query)
        )
      );
    }
    res.json({ items: items.sort((a, b) => a.name.localeCompare(b.name)) });
  } catch {
    res.status(502).json({ error: 'SQLite workspace backend is unreachable.' });
  }
});

app.get('/api/voice/store/parties', async (req: Request, res: Response) => {
  const uid = localToolOwner(req, res);
  if (!uid) return;
  try {
    const live = await fetchLiveAastraWorkspace(uid);
    const query = clampText(req.query.query, 80).toLowerCase();
    const favoritesOnly = String(req.query.favorites_only || '') === '1';
    let parties = live.parties;
    if (favoritesOnly) parties = parties.filter((p) => p.isFavorite);
    if (query) parties = parties.filter((p) => p.name.toLowerCase().includes(query));
    res.json({
      parties: parties.sort(
        (a, b) => Number(b.isFavorite) - Number(a.isFavorite) || a.name.localeCompare(b.name)
      ),
    });
  } catch {
    res.status(502).json({ error: 'SQLite workspace backend is unreachable.' });
  }
});

app.get('/api/voice/store/ledger', async (req: Request, res: Response) => {
  const uid = localToolOwner(req, res);
  if (!uid) return;
  try {
    const live = await fetchLiveAastraWorkspace(uid);
    const category = clampText(req.query.category, 40);
    const limitRaw = Number(req.query.limit || 10);
    const limit = Number.isFinite(limitRaw)
      ? Math.min(Math.max(Math.round(limitRaw), 1), 50)
      : 10;
    let entries = live.ledger;
    if (category && VALID_LEDGER_CATEGORIES.has(category)) {
      entries = entries.filter((r) => r.category === category);
    }
    entries = entries.sort((a, b) => b.createdAt - a.createdAt).slice(0, limit);
    res.json({ entries });
  } catch {
    res.status(502).json({ error: 'SQLite workspace backend is unreachable.' });
  }
});

app.post('/api/voice/store/ledger', async (req: Request, res: Response) => {
  const uid = localToolOwner(req, res);
  if (!uid) return;
  const description = clampText(req.body?.description, 200);
  const category = clampText(req.body?.category, 40);
  const amount = clampNumber(req.body?.amount, 0.01, 100_000_000);
  const sourceRaw = clampText(req.body?.source, 30);
  const source = VALID_SOURCES.has(sourceRaw) ? sourceRaw : 'Voice';
  const partyName = clampText(req.body?.partyName, 80);
  const partyRoleRaw = clampText(req.body?.partyRole, 20);
  const partyRole: 'Customer' | 'Retailer' = VALID_PARTY_ROLES.has(partyRoleRaw)
    ? (partyRoleRaw as 'Customer' | 'Retailer')
    : category === 'Purchase' || category === 'Purchase Return'
      ? 'Retailer'
      : 'Customer';
  const dateLabel = clampText(req.body?.date, 30);
  const billDate = /^\d{4}-\d{2}-\d{2}$/.test(dateLabel)
    ? dateLabel
    : new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Kathmandu' });

  if (description.length < 2) {
    res.status(400).json({ error: 'Enter a description (at least 2 characters).' });
    return;
  }
  if (!VALID_LEDGER_CATEGORIES.has(category)) {
    res.status(400).json({ error: 'Choose a valid accounting category.' });
    return;
  }
  if (amount === null) {
    res.status(400).json({ error: 'Enter a positive amount.' });
    return;
  }

  try {
    const live = await fetchLiveAastraWorkspace(uid);
    const requestedItemName = clampText(req.body?.itemName ?? req.body?.item_name, 120);
    const requestedSku = clampText(req.body?.sku, 32);
    const units = parseVoicePurchaseUnits(description, req.body?.units ?? req.body?.quantity);
    let matchedItem: InventoryRecord | undefined;
    let inventoryNumericId: number | undefined;
    let stockItem: InventoryRecord | null = null;

    const candidateName =
      requestedItemName ||
      (category === 'Purchase' || (category === 'Sale' && units > 0)
        ? extractVoiceItemName(description)
        : '');
    if (
      (category === 'Purchase' ||
        category === 'Sale' ||
        category === 'Sales Return' ||
        category === 'Purchase Return') &&
      (candidateName || requestedSku)
    ) {
      matchedItem = findMatchingInventoryItem(live.inventory, candidateName, requestedSku);
      if (matchedItem && matchedItem.id.startsWith('aastra-inv-')) {
        const parsedId = Number.parseInt(matchedItem.id.slice('aastra-inv-'.length), 10);
        const canDeduct =
          category === 'Purchase' ||
          category === 'Sales Return' ||
          requestedItemName !== '' ||
          requestedSku !== '' ||
          matchedItem.stock >= Math.max(1, units || 1);
        if (Number.isFinite(parsedId) && (units > 0 || category === 'Purchase') && canDeduct) {
          inventoryNumericId = parsedId;
        }
      } else if (category === 'Purchase' && candidateName && units > 0) {
        const unitCost = Math.round((amount / units) * 100) / 100;
        const invCreateRes = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/inventory`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            name: candidateName,
            sku: requestedSku || '',
            category: clampText(req.body?.itemCategory, 50) || 'General',
            quantity: 0,
            unit: 'units',
            unit_cost: unitCost,
            reorder_threshold: 5,
            selling_price: Math.ceil(unitCost * 1.2 * 100) / 100,
            supplier_name: partyName || 'Local Supplier',
          }),
        });
        if (invCreateRes.ok) {
          const createdInv = (await invCreateRes.json()) as BackendInventoryItem;
          inventoryNumericId = createdInv.id;
          stockItem = mapBackendInventoryItem(uid, { ...createdInv, quantity: units });
        }
      }
    }

    const effectiveQty = inventoryNumericId !== undefined ? Math.max(1, units || 1) : 1;
    const aastraType = mapLedgerCategoryToAastraType(category);
    const rawPaymentStatus = clampText(
      req.body?.paymentStatus ?? req.body?.payment_status,
      16
    ).toLowerCase();
    const paymentStatus =
      aastraType === 'sale' &&
      partyName &&
      ['paid', 'udharo', 'partial'].includes(rawPaymentStatus)
        ? rawPaymentStatus
        : 'paid';
    const rawPaidAmount =
      paymentStatus === 'partial'
        ? clampNumber(req.body?.paidAmount ?? req.body?.paid_amount, 0.01, amount - 0.01)
        : null;
    const txRes = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/transactions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        type: aastraType,
        vendor_or_customer: partyName || (aastraType === 'sale' ? 'Walk-in Customer' : 'Direct Vendor'),
        description,
        amount,
        ...(inventoryNumericId !== undefined
          ? { inventory_id: inventoryNumericId, quantity: effectiveQty }
          : {}),
        payment_status: paymentStatus,
        ...(rawPaidAmount !== null ? { paid_amount: rawPaidAmount } : {}),
        bill_date: billDate,
        category_label: category,
        source,
      }),
    });

    if (!txRes.ok) {
      const failure = (await txRes.json().catch(() => ({}))) as { detail?: string };
      res.status(txRes.status).json({ error: failure.detail || 'Could not record transaction.' });
      return;
    }

    const tx = (await txRes.json()) as {
      id: number;
      vendor_or_customer: string;
      total_amount: number;
      bill_date: string | null;
      created_at: string;
    };

    let upsertedParty: PartyRecord | null = null;
    if (partyName) {
      const existingParty = live.parties.find((p) => p.name.toLowerCase() === partyName.toLowerCase());
      if (existingParty) {
        upsertedParty = existingParty;
      } else if (aastraType !== 'sale') {
        const custRes = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/customers`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            name: partyName,
            phone: '',
            email: '',
            address: '',
            notes: 'Added via AASTRA voice',
            party_type: partyRole === 'Retailer' ? 'retailer' : 'customer',
            is_favorite: false,
          }),
        });
        if (custRes.ok) {
          const cust = (await custRes.json()) as BackendCustomerSummary;
          upsertedParty = mapBackendParty(uid, cust);
        }
      }
    }

    if (inventoryNumericId !== undefined && matchedItem) {
      const sign = category === 'Purchase' || category === 'Sales Return' ? 1 : -1;
      stockItem = { ...matchedItem, stock: Math.max(0, matchedItem.stock + sign * effectiveQty) };
    }

    const entry: LedgerRecord = {
      id: `aastra-tx-${tx.id}`,
      ownerId: uid,
      date: tx.bill_date || billDate,
      description,
      category,
      amount: tx.total_amount,
      source,
      partyName: tx.vendor_or_customer,
      createdAt: Date.parse(tx.created_at) || Date.now(),
    };

    notifyWorkspaceRefresh(uid);
    res.status(201).json({ entry, party: upsertedParty, stockItem });
  } catch {
    res.status(502).json({ error: 'SQLite workspace backend is unreachable.' });
  }
});

app.post('/api/voice/store/inventory', async (req: Request, res: Response) => {
  const uid = localToolOwner(req, res);
  if (!uid) return;
  const name = clampText(req.body?.name, 120);
  const rawSku = clampText(req.body?.sku, 32)
    .toUpperCase()
    .replace(/\s+/g, '-')
    .replace(/[^A-Z0-9_-]/g, '');
  const category = clampText(req.body?.category, 50) || 'General';
  const unit = clampText(req.body?.unit, 24) || 'units';
  const supplier = clampText(req.body?.supplier, 100) || 'Local Supplier';
  const stock = clampNumber(req.body?.stock ?? 0, 0, 1_000_000);
  const reorderAt = clampNumber(req.body?.reorderAt ?? 5, 0, 1_000_000);
  const unitCost = clampNumber(req.body?.unitCost ?? 0, 0, 100_000_000);
  const unitPrice = clampNumber(req.body?.unitPrice ?? 0, 0, 100_000_000);

  if (name.length < 2) {
    res.status(400).json({ error: 'Enter an item name (at least 2 characters).' });
    return;
  }
  if (stock === null || reorderAt === null || unitCost === null || unitPrice === null) {
    res.status(400).json({ error: 'Enter valid non-negative stock, reorder, and price values.' });
    return;
  }

  try {
    const upstream = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/inventory`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name,
        sku: rawSku || '',
        category,
        quantity: stock,
        unit,
        unit_cost: unitCost,
        reorder_threshold: reorderAt,
        selling_price: unitPrice,
        supplier_name: supplier,
      }),
    });
    if (!upstream.ok) {
      const failure = (await upstream.json().catch(() => ({}))) as { detail?: string };
      res.status(upstream.status).json({ error: failure.detail || 'Could not create inventory item.' });
      return;
    }
    const created = (await upstream.json()) as BackendInventoryItem;
    notifyWorkspaceRefresh(uid);
    res.status(201).json({ item: mapBackendInventoryItem(uid, created) });
  } catch {
    res.status(502).json({ error: 'SQLite workspace backend is unreachable.' });
  }
});

app.post('/api/voice/store/inventory/stock', async (req: Request, res: Response) => {
  const uid = localToolOwner(req, res);
  if (!uid) return;
  const needle = clampText(req.body?.item, 120);
  if (!needle) {
    res.status(400).json({ error: 'item is required.' });
    return;
  }

  try {
    const live = await fetchLiveAastraWorkspace(uid);
    const match = findMatchingInventoryItem(live.inventory, needle);
    if (!match || !match.id.startsWith('aastra-inv-')) {
      res.status(404).json({ error: `No inventory item matches "${needle}".` });
      return;
    }
    const numId = Number.parseInt(match.id.slice('aastra-inv-'.length), 10);
    let nextStock: number | null = null;
    if (req.body?.stock !== undefined && req.body?.stock !== null) {
      nextStock = clampNumber(req.body.stock, 0, 1_000_000);
    } else if (req.body?.delta !== undefined && req.body?.delta !== null) {
      const delta = clampNumber(req.body.delta, -1_000_000, 1_000_000);
      if (delta !== null) nextStock = clampNumber(match.stock + delta, 0, 1_000_000);
    }
    if (nextStock === null) {
      res.status(400).json({ error: 'Provide a valid stock total or delta.' });
      return;
    }

    const upstream = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/inventory/${numId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ quantity: Math.round(nextStock) }),
    });
    if (!upstream.ok) {
      const err = (await upstream.json().catch(() => ({}))) as { detail?: string };
      res.status(upstream.status).json({ error: err.detail || 'Could not update inventory stock.' });
      return;
    }
    const updated = (await upstream.json()) as BackendInventoryItem;
    notifyWorkspaceRefresh(uid);
    res.json({ item: mapBackendInventoryItem(uid, updated) });
  } catch {
    res.status(502).json({ error: 'SQLite workspace backend is unreachable.' });
  }
});

app.post('/api/voice/store/parties/favorite', async (req: Request, res: Response) => {
  const uid = localToolOwner(req, res);
  if (!uid) return;
  const name = clampText(req.body?.name, 80);
  if (name.length < 2) {
    res.status(400).json({ error: 'Enter a customer or retailer name.' });
    return;
  }
  const roleRaw = clampText(req.body?.role, 20);
  const role: 'Customer' | 'Retailer' = VALID_PARTY_ROLES.has(roleRaw)
    ? (roleRaw as 'Customer' | 'Retailer')
    : 'Customer';

  try {
    const live = await fetchLiveAastraWorkspace(uid);
    const existing = live.parties.find((p) => p.name.toLowerCase() === name.toLowerCase());
    if (existing) {
      const numId = parseCustomerNumericId(existing.id);
      if (numId !== null) {
        const patchBody: Record<string, unknown> = { is_favorite: true };
        if (roleRaw) patchBody.party_type = role === 'Retailer' ? 'retailer' : 'customer';
        const updRes = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/customers/${numId}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(patchBody),
        });
        if (!updRes.ok) {
          const err = (await updRes.json().catch(() => ({}))) as { detail?: string };
          res.status(updRes.status).json({ error: err.detail || 'Could not star contact.' });
          return;
        }
        const cust = (await updRes.json()) as BackendCustomerSummary;
        notifyWorkspaceRefresh(uid);
        res.json({ party: mapBackendParty(uid, cust) });
        return;
      }
    }

    const createRes = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/customers`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name,
        phone: '',
        email: '',
        address: '',
        notes: 'Added by AASTRA',
        party_type: role === 'Retailer' ? 'retailer' : 'customer',
        is_favorite: true,
      }),
    });
    if (!createRes.ok) {
      const err = (await createRes.json().catch(() => ({}))) as { detail?: string };
      res.status(createRes.status).json({ error: err.detail || 'Could not create favorite contact.' });
      return;
    }
    const cust = (await createRes.json()) as BackendCustomerSummary;
    notifyWorkspaceRefresh(uid);
    res.status(201).json({ party: mapBackendParty(uid, cust) });
  } catch {
    res.status(502).json({ error: 'SQLite workspace backend is unreachable.' });
  }
});

// ============================================================================
// PYTHON VOICE BRIDGE PROXY (`/api/voice/*` -> `VOICE_BACKEND_URL` on 8765)
// ============================================================================

async function proxyToVoiceBridge(
  req: Request,
  res: Response,
  targetPath: string,
  method: 'GET' | 'POST' = 'GET'
): Promise<void> {
  try {
    const init: RequestInit = {
      method,
      headers: { 'Content-Type': 'application/json' },
    };
    if (method === 'POST') {
      init.body = JSON.stringify(req.body ?? {});
    }
    const upstream = await fetch(`${VOICE_BACKEND_URL}${targetPath}`, init);
    const text = await upstream.text();
    res.status(upstream.status);
    res.setHeader(
      'Content-Type',
      upstream.headers.get('content-type') || 'application/json; charset=utf-8'
    );
    res.send(text);
  } catch {
    res.status(503).json({
      ok: false,
      offline: true,
      error: `Python voice bridge is offline (${VOICE_BACKEND_URL}). Start it with "python main.py".`,
    });
  }
}

app.get('/api/voice/health', async (_req: Request, res: Response) => {
  try {
    const upstream = await fetch(`${VOICE_BACKEND_URL}/health`, {
      signal: AbortSignal.timeout(1500),
    });
    const text = await upstream.text();
    res.status(upstream.status).type('application/json').send(text);
  } catch {
    res.json({ ok: false, offline: true, service: 'aastra-voice-bridge' });
  }
});

app.get('/api/voice/state', async (_req: Request, res: Response) => {
  try {
    const upstream = await fetch(`${VOICE_BACKEND_URL}/api/aastra/state`, {
      signal: AbortSignal.timeout(3000),
    });
    const text = await upstream.text();
    res.status(upstream.status).type('application/json').send(text);
  } catch {
    res.json({ ok: false, backend_ready: false, offline: true, running: false });
  }
});

app.post('/api/voice/owner', requireAuth, (req: AuthedRequest, res: Response) => {
  req.body = { ...(req.body ?? {}), owner_id: req.currentUser!.id };
  void proxyToVoiceBridge(req, res, '/api/aastra/owner', 'POST');
});

app.post('/api/voice/start', requireAuth, (req: AuthedRequest, res: Response) => {
  req.body = { ...(req.body ?? {}), owner_id: req.currentUser!.id };
  void proxyToVoiceBridge(req, res, '/api/aastra/start', 'POST');
});

app.post('/api/voice/stop', requireAuth, (req: Request, res: Response) => {
  void proxyToVoiceBridge(req, res, '/api/aastra/stop', 'POST');
});

app.post('/api/voice/mode', requireAuth, (req: Request, res: Response) => {
  void proxyToVoiceBridge(req, res, '/api/aastra/mode', 'POST');
});

app.post('/api/voice/language', requireAuth, (req: Request, res: Response) => {
  void proxyToVoiceBridge(req, res, '/api/aastra/language', 'POST');
});

app.post('/api/voice/clear', requireAuth, (req: Request, res: Response) => {
  void proxyToVoiceBridge(req, res, '/api/aastra/clear', 'POST');
});

app.post('/api/voice/text', requireAuth, (req: AuthedRequest, res: Response) => {
  req.body = { ...(req.body ?? {}), owner_id: req.currentUser!.id };
  void proxyToVoiceBridge(req, res, '/api/aastra/text', 'POST');
});

app.get('/api/voice/events', async (req: Request, res: Response) => {
  const controller = new AbortController();
  req.on('close', () => controller.abort());
  try {
    const upstream = await fetch(`${VOICE_BACKEND_URL}/api/aastra/events`, {
      signal: controller.signal,
    });
    if (!upstream.ok || !upstream.body) {
      res.status(503).json({ ok: false, offline: true });
      return;
    }
    res.setHeader('Content-Type', 'text/event-stream; charset=utf-8');
    res.setHeader('Cache-Control', 'no-cache');
    res.setHeader('Connection', 'keep-alive');
    res.flushHeaders?.();

    const reader = upstream.body.getReader();
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      if (value) res.write(value);
    }
    res.end();
  } catch {
    if (!res.headersSent) {
      res.status(503).json({ ok: false, offline: true });
    } else {
      res.end();
    }
  }
});

// ============================================================================
// PYTHON AASTRA BACKEND AUTO-START SUPERVISOR (1-Command DX!)
// ============================================================================
let pythonBackendProc: ChildProcess | null = null;
let voiceBridgeProc: ChildProcess | null = null;

async function isPythonBackendHealthy(): Promise<boolean> {
  try {
    const res = await fetch(`${AASTRA_BACKEND_URL}/health`, {
      signal: AbortSignal.timeout(1200),
    });
    return res.ok;
  } catch {
    return false;
  }
}

async function isVoiceBridgeHealthy(): Promise<boolean> {
  try {
    const res = await fetch(`${VOICE_BACKEND_URL}/health`, {
      signal: AbortSignal.timeout(1200),
    });
    return res.ok;
  } catch {
    return false;
  }
}

function stopManagedPythonChildren(): void {
  if (pythonBackendProc && !pythonBackendProc.killed) {
    pythonBackendProc.kill('SIGTERM');
  }
  if (voiceBridgeProc && !voiceBridgeProc.killed) {
    voiceBridgeProc.kill('SIGTERM');
  }
}

let pythonCleanupRegistered = false;
function registerPythonCleanupHooks(): void {
  if (pythonCleanupRegistered) return;
  pythonCleanupRegistered = true;
  process.once('SIGINT', () => {
    stopManagedPythonChildren();
    process.exit(0);
  });
  process.once('SIGTERM', () => {
    stopManagedPythonChildren();
    process.exit(0);
  });
  process.once('exit', stopManagedPythonChildren);
}

async function ensurePythonBackendRunning(): Promise<void> {
  if (process.env.AASTRA_AUTO_START_BACKEND === 'false') {
    return;
  }
  if (await isPythonBackendHealthy()) {
    console.log(`[aastra] Python AASTRA backend already running at ${AASTRA_BACKEND_URL}`);
    return;
  }

  let parsedUrl: URL;
  try {
    parsedUrl = new URL(AASTRA_BACKEND_URL);
  } catch {
    return;
  }
  if (!['127.0.0.1', 'localhost'].includes(parsedUrl.hostname)) {
    return;
  }

  const backendDir = path.resolve(process.cwd(), 'backend');
  if (!fs.existsSync(backendDir)) {
    return;
  }

  const backendPort = parsedUrl.port || '8000';
  const venvUvicorn = path.join(backendDir, '.venv', 'bin', 'uvicorn');
  const cmd = fs.existsSync(venvUvicorn) ? venvUvicorn : 'uv';
  const args = fs.existsSync(venvUvicorn)
    ? ['aastra.main:app', '--host', '127.0.0.1', '--port', backendPort]
    : ['run', '--offline', '--no-sync', 'uvicorn', 'aastra.main:app', '--host', '127.0.0.1', '--port', backendPort];

  console.log(`[aastra] Auto-starting Python AASTRA backend on port ${backendPort}...`);
  const child = spawn(cmd, args, {
    cwd: backendDir,
    stdio: ['ignore', 'pipe', 'pipe'],
    env: process.env,
  });
  pythonBackendProc = child;

  child.stdout?.on('data', (chunk: Buffer) => {
    const text = chunk.toString().trim();
    if (text) console.log(`[aastra-py] ${text}`);
  });
  child.stderr?.on('data', (chunk: Buffer) => {
    const text = chunk.toString().trim();
    if (text) console.log(`[aastra-py] ${text}`);
  });
  child.on('exit', (code) => {
    if (pythonBackendProc === child) {
      pythonBackendProc = null;
    }
    if (code !== null && code !== 0) {
      console.warn(`[aastra-py] Backend exited with code ${code}`);
    }
  });

  registerPythonCleanupHooks();

  for (let attempt = 0; attempt < 25; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 400));
    if (await isPythonBackendHealthy()) {
      console.log(`[aastra] Python AASTRA backend is live at ${AASTRA_BACKEND_URL}`);
      return;
    }
  }
  console.warn(`[aastra] Python backend did not become healthy in time; website will keep retrying on requests.`);
}

async function ensureVoiceBridgeRunning(): Promise<void> {
  if (process.env.AASTRA_AUTO_START_VOICE === 'false') {
    return;
  }
  if (await isVoiceBridgeHealthy()) {
    console.log(`[aastra] Python voice bridge already running at ${VOICE_BACKEND_URL}`);
    return;
  }

  let parsedUrl: URL;
  try {
    parsedUrl = new URL(VOICE_BACKEND_URL);
  } catch {
    return;
  }
  if (!['127.0.0.1', 'localhost'].includes(parsedUrl.hostname)) {
    return;
  }

  const backendDir = path.resolve(process.cwd(), 'backend');
  const voiceServerPy = path.join(backendDir, 'server.py');
  if (!fs.existsSync(voiceServerPy)) {
    return;
  }

  const voicePort = parsedUrl.port || '8765';
  const venvPyUnix = path.join(backendDir, '.venv', 'bin', 'python');
  const venvPyWin = path.join(backendDir, '.venv', 'Scripts', 'python.exe');
  const pyCmd = fs.existsSync(venvPyUnix)
    ? venvPyUnix
    : fs.existsSync(venvPyWin)
      ? venvPyWin
      : 'python3';

  console.log(`[aastra] Auto-starting Python voice bridge (Deepgram) on port ${voicePort}...`);
  const child = spawn(pyCmd, ['-m', 'backend.server'], {
    cwd: process.cwd(),
    stdio: ['ignore', 'pipe', 'pipe'],
    env: {
      ...process.env,
      AASTRA_BACKEND_HOST: parsedUrl.hostname,
      AASTRA_BACKEND_PORT: voicePort,
      AASTRA_FRONTEND_URL: `http://127.0.0.1:${PORT}`,
    },
  });
  voiceBridgeProc = child;

  child.stdout?.on('data', (chunk: Buffer) => {
    const text = chunk.toString().trim();
    if (text) console.log(`[aastra-voice] ${text}`);
  });
  child.stderr?.on('data', (chunk: Buffer) => {
    const text = chunk.toString().trim();
    if (text) console.log(`[aastra-voice] ${text}`);
  });
  child.on('exit', (code) => {
    if (voiceBridgeProc === child) {
      voiceBridgeProc = null;
    }
    if (code !== null && code !== 0) {
      console.warn(`[aastra-voice] Voice bridge exited with code ${code}`);
    }
  });

  registerPythonCleanupHooks();

  for (let attempt = 0; attempt < 20; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 350));
    if (await isVoiceBridgeHealthy()) {
      console.log(`[aastra] Python voice bridge is live at ${VOICE_BACKEND_URL}`);
      return;
    }
  }
  console.warn(`[aastra] Python voice bridge did not become healthy in time; frontend will keep retrying.`);
}

// ============================================================================
// SERVER BOOTSTRAP (Vite Middleware in Dev, Static `dist/` in Production)
// ============================================================================
async function startServer() {
  await ensurePythonBackendRunning();
  await ensureVoiceBridgeRunning();
  const server = createServer(app);

  if (!IS_PROD) {
    const vite = await createViteServer({
      server: { middlewareMode: true, ws: { server } },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(process.cwd(), 'dist');
    app.use(express.static(distDir));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  server.listen(PORT, process.env.HOST || '0.0.0.0', () => {
    console.log(`AASTRA server running on http://0.0.0.0:${PORT}`);
  });
}

void startServer();
