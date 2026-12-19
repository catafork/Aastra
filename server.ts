/**
 * Express serves the React site and authenticates the workspace API.
 * Account/session data and party preferences live in the local JSON file.
 * All stock, transactions and customer balances live in FastAPI's SQLite store.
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

const PORT = Number(process.env.PORT || 3000);
const IS_PROD = process.env.NODE_ENV === 'production';
const AASTRA_BACKEND_URL = (process.env.AASTRA_BACKEND_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');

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
  paidAmount?: number;
  customerId?: string;
  isPayment?: boolean;
  items?: Array<{name: string; quantity: number; unit_price: number; total: number}>;
  source: string;
  partyName?: string; // Optional link to a Customer or Retailer name
  createdAt: number;
}

/**
 * Customer or Retailer (supplier) contact record.
 * Supports the Favorite star tag (`isFavorite`) requested for repeat buyers/sellers.
 * TODO (Backend): Create SQL table `parties` with composite unique index `(owner_id, lower(name))`.
 */
interface PartyRecord {
  id: string;
  ownerId: string; // Foreign key -> users.id
  name: string;
  role: 'Customer' | 'Retailer';
  phone: string;
  note: string;
  balance?: number;
  totalPaid?: number;
  totalPurchases?: number;
  isFavorite: boolean;
  createdAt: string;
}

interface DatabaseState {
  users: UserRecord[];
  sessions: SessionRecord[];
  inventory: InventoryRecord[];
  ledger: LedgerRecord[];
  parties: PartyRecord[];
}

function emptyDb(): DatabaseState {
  return { users: [], sessions: [], inventory: [], ledger: [], parties: [] };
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
      inventory: Array.isArray(parsed.inventory) ? parsed.inventory : [],
      ledger: Array.isArray(parsed.ledger) ? parsed.ledger : [],
      parties: Array.isArray(parsed.parties) ? parsed.parties : [],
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
      for (const stream of streams.get(user.id) ?? []) stream.write('data: refresh\n\n');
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
  if (!/^\/api\/(?:chat|bills\/upload|actions\/\d+\/(?:confirm|cancel)|demo\/reset)$/.test(targetPath)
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
    if (upstream.ok && targetPath === '/api/demo/reset') {
      db.parties = db.parties.filter(p => p.ownerId !== uid);
      saveDb(db);
    }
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
    transactions: Array<{
      id: number;
      type: string;
      vendor_or_customer: string;
      payment_status: string;
      total_amount: number;
      bill_number: string | null;
      bill_date: string | null;
      audit_status: string;
      audit_notes: string;
      customer_id: number | null;
      paid_amount: number;
      items: Array<{ name: string; quantity: number; unit_price: number; total: number }>;
      created_at: string;
    }>;
  };
  const custData = (await custRes.json()) as {
    summary: Record<string, unknown>;
    customers: Array<{
      id: number;
      name: string;
      phone: string;
      address: string;
      total_paid: number;
      total_purchases: number;
      udharo_balance: number;
      notes: string;
      created_at: string;
    }>;
  };
  const alertsData = alertsRes.ok ? ((await alertsRes.json()) as Record<string, unknown>) : null;
  const pulseData = pulseRes.ok ? ((await pulseRes.json()) as Record<string, unknown>) : null;
  const loanData = loanRes.ok ? ((await loanRes.json()) as Record<string, unknown>) : null;

  const flatItems = invData.categories.flatMap((cat) => cat.items);
  const inventory: InventoryRecord[] = flatItems.map((item) => ({
    id: `aastra-inv-${item.id}`,
    ownerId: uid,
    sku: item.sku,
    name: item.name,
    category: item.category,
    stock: item.quantity,
    unitCost: item.unit_cost,
    unit: item.unit,
    reorderAt: item.reorder_threshold,
    unitPrice: item.selling_price,
    supplier: item.supplier_name,
  }));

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
      : tx.type === 'customer_payment' ? 'Udharo payment' : tx.audit_notes || tx.type;
    const statusTag =
      tx.audit_status === 'flagged'
        ? ' [Flagged Bill]'
        : tx.payment_status === 'udharo'
          ? ' [Udharo]'
          : tx.payment_status === 'partial'
            ? ' [Partial Udharo]'
            : '';
    const refTag = tx.bill_number ? ` (${tx.bill_number})` : '';
    const inferredSource = tx.audit_notes.includes('(Source: Manual)')
      ? 'Manual'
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
      paidAmount: tx.paid_amount,
      items: tx.items,
      isPayment: tx.type === 'customer_payment' && !tx.audit_notes.startsWith('['),
      customerId: tx.customer_id ? `aastra-cust-${tx.customer_id}` : undefined,
      source: inferredSource,
      partyName: tx.vendor_or_customer,
      createdAt: Date.parse(tx.created_at) || Date.now(),
    };
  });

  // Preserve any local favorite stars keyed by lowercase party name.
  const localPartyByName = new Map(
    db.parties
      .filter((p) => p.ownerId === uid)
      .map((p) => [p.name.toLowerCase(), p])
  );

  const parties: PartyRecord[] = custData.customers.map((c) => {
    const udharoLabel =
      c.udharo_balance > 0
        ? `Udharo: Rs. ${c.udharo_balance.toLocaleString('en-IN')}`
        : 'Udharo settled';
    const localPref = localPartyByName.get(c.name.toLowerCase());
    return {
      id: `aastra-cust-${c.id}`,
      ownerId: uid,
      name: c.name,
      role: 'Customer',
      phone: c.phone,
      balance: c.udharo_balance,
      totalPaid: c.total_paid,
      totalPurchases: c.total_purchases,
      note: c.notes ? `${udharoLabel} · ${c.notes}` : udharoLabel,
      isFavorite: localPref ? localPref.isFavorite : c.name.toLowerCase() === 'ramesh',
      createdAt: c.created_at,
    };
  });

  const seenSuppliers = new Set(parties.map(p => p.name.toLowerCase()));
  for (const item of flatItems) {
    const key = item.supplier_name.toLowerCase();
    if (!item.supplier_name || key === 'local supplier' || seenSuppliers.has(key)) continue;
    seenSuppliers.add(key);
    const localPref = localPartyByName.get(key);
    parties.push({
      id: `aastra-sup-${encodeURIComponent(key)}`,
      ownerId: uid,
      name: item.supplier_name,
      role: 'Retailer',
      phone: item.supplier_contact,
      note: `Supplier · ${item.category}`,
      isFavorite: Boolean(localPref?.isFavorite),
      createdAt: new Date().toISOString(),
    });
  }

  for (const tx of ledger) {
    const key = tx.partyName?.toLowerCase();
    if (!key || seenSuppliers.has(key) || !['Purchase', 'Purchase Return'].includes(tx.category)) continue;
    seenSuppliers.add(key);
    const pref = localPartyByName.get(key);
    parties.push({ id: `aastra-sup-${encodeURIComponent(key)}`, ownerId: uid, name: tx.partyName!,
      role: 'Retailer', phone: pref?.phone || '', note: pref?.note || 'Supplier',
      isFavorite: Boolean(pref?.isFavorite), createdAt: tx.date });
  }
  // Also include any user-added Retailer contacts that do not yet have inventory items.
  for (const local of db.parties.filter((p) => p.ownerId === uid && p.role === 'Retailer')) {
    if (!seenSuppliers.has(local.name.toLowerCase())) {
      parties.push(local);
    }
  }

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

function upsertLocalFavoritePref(
  uid: string,
  name: string,
  role: 'Customer' | 'Retailer',
  isFavorite: boolean,
  phone = '',
  note = ''
): PartyRecord {
  const existing = db.parties.find(
    (p) => p.ownerId === uid && p.name.toLowerCase() === name.toLowerCase()
  );
  if (existing) {
    existing.isFavorite = isFavorite;
    if (phone) existing.phone = phone;
    if (note) existing.note = note;
    existing.role = role;
    saveDb(db);
    return existing;
  }
  const created: PartyRecord = {
    id: safeId('pty'),
    ownerId: uid,
    name,
    role,
    phone,
    note,
    isFavorite,
    createdAt: new Date().toISOString(),
  };
  db.parties.push(created);
  saveDb(db);
  return created;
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
// PARTIES (CUSTOMERS & RETAILERS WITH FAVORITE TAG)
// ============================================================================

/** Create a new Customer or Retailer contact (synced with SQLite Customers Space). */
app.post('/api/parties', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const name = clampText(req.body?.name, 80);
  const roleRaw = clampText(req.body?.role, 20);
  const role: 'Customer' | 'Retailer' = VALID_PARTY_ROLES.has(roleRaw)
    ? (roleRaw as 'Customer' | 'Retailer')
    : 'Customer';
  const phone = clampText(req.body?.phone, 24);
  const note = clampText(req.body?.note, 160);
  const isFavorite = Boolean(req.body?.isFavorite);

  if (name.length < 2) {
    res.status(400).json({ error: 'Enter a customer or retailer name.' });
    return;
  }

  if (role === 'Customer') {
    try {
      const upstream = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/customers`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, phone, notes: note }),
      });
      if (upstream.ok) {
        const cust = (await upstream.json()) as {
          id: number;
          name: string;
          phone: string;
          udharo_balance: number;
          notes: string;
          created_at: string;
        };
        if (req.body?.isFavorite !== undefined) {
          upsertLocalFavoritePref(uid, cust.name, 'Customer', isFavorite, cust.phone, cust.notes);
        }
        const udharoLabel =
          cust.udharo_balance > 0
            ? `Udharo: Rs. ${cust.udharo_balance.toLocaleString('en-IN')}`
            : 'Udharo settled';
        res.status(201).json({
          party: {
            id: `aastra-cust-${cust.id}`,
            ownerId: uid,
            name: cust.name,
            role: 'Customer' as const,
            phone: cust.phone,
            note: cust.notes ? `${udharoLabel} · ${cust.notes}` : udharoLabel,
            isFavorite,
            createdAt: cust.created_at,
          },
        });
        return;
      }
      res.status(upstream.status).json({error: 'Check customer details.'});
      return;
    } catch {
      res.status(502).json({error: 'Cannot reach the live workspace.'});
      return;
    }
  }

  const saved = upsertLocalFavoritePref(uid, name, role, isFavorite, phone, note);
  res.status(201).json({ party: saved });
});

/** Toggle favorite star or update customer/retailer details. */
app.patch('/api/parties/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const id = String(req.params.id || '');

  if (id.startsWith('aastra-cust-')) {
    const numId = Number.parseInt(id.slice('aastra-cust-'.length), 10);
    try {
      const detailRes = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/customers/${numId}`);
      if (!detailRes.ok) {
        res.status(404).json({ error: 'Customer not found.' });
        return;
      }
      const detail = (await detailRes.json()) as {
        customer: {
          id: number;
          name: string;
          phone: string;
          udharo_balance: number;
          notes: string;
          created_at: string;
        };
      };
      let cust = detail.customer;
      const patchBody: Record<string, string> = {};
      if (typeof req.body?.name === 'string' && clampText(req.body.name, 80).length >= 2) {
        patchBody.name = clampText(req.body.name, 80);
      }
      if (typeof req.body?.phone === 'string') patchBody.phone = clampText(req.body.phone, 24);
      if (typeof req.body?.note === 'string') patchBody.notes = clampText(req.body.note, 160);
      if (Object.keys(patchBody).length > 0) {
        const updRes = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/customers/${numId}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(patchBody),
        });
        if (!updRes.ok) {
          res.status(updRes.status).json({error: 'Could not update customer.'});
          return;
        }
        cust = (await updRes.json()) as typeof cust;
      }
      const nextFav =
        typeof req.body?.isFavorite === 'boolean'
          ? req.body.isFavorite
          : Boolean(
              db.parties.find(
                (p) => p.ownerId === uid && p.name.toLowerCase() === cust.name.toLowerCase()
              )?.isFavorite
            );
      upsertLocalFavoritePref(uid, cust.name, 'Customer', nextFav, cust.phone, cust.notes);
      const udharoLabel =
        cust.udharo_balance > 0
          ? `Udharo: Rs. ${cust.udharo_balance.toLocaleString('en-IN')}`
          : 'Udharo settled';
      res.json({
        party: {
          id,
          ownerId: uid,
          name: cust.name,
          role: 'Customer',
          phone: cust.phone,
          note: cust.notes ? `${udharoLabel} · ${cust.notes}` : udharoLabel,
          isFavorite: nextFav,
          createdAt: cust.created_at,
        },
      });
      return;
    } catch {
      res.status(502).json({ error: 'AASTRA backend is unreachable.' });
      return;
    }
  }

  if (id.startsWith('aastra-sup-')) {
    const supKey = decodeURIComponent(id.slice('aastra-sup-'.length));
    const displayName = clampText(req.body?.name, 80) || supKey;
    const nextFav = typeof req.body?.isFavorite === 'boolean' ? req.body.isFavorite : true;
    const saved = upsertLocalFavoritePref(uid, displayName, 'Retailer', nextFav);
    res.json({
      party: {
        ...saved,
        id,
      },
    });
    return;
  }

  const party = db.parties.find((p) => p.id === id && p.ownerId === uid);
  if (!party) {
    res.status(404).json({ error: 'Contact not found.' });
    return;
  }
  if (typeof req.body?.isFavorite === 'boolean') {
    party.isFavorite = req.body.isFavorite;
  }
  if (typeof req.body?.name === 'string' && clampText(req.body.name, 80).length >= 2) {
    party.name = clampText(req.body.name, 80);
  }
  if (typeof req.body?.role === 'string' && VALID_PARTY_ROLES.has(req.body.role)) {
    party.role = req.body.role as 'Customer' | 'Retailer';
  }
  if (typeof req.body?.phone === 'string') {
    party.phone = clampText(req.body.phone, 24);
  }
  if (typeof req.body?.note === 'string') {
    party.note = clampText(req.body.note, 160);
  }
  saveDb(db);
  res.json({ party });
});

app.delete('/api/parties/:id', requireAuth, async (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const id = String(req.params.id || '');

  if (id.startsWith('aastra-cust-')) {
    const numId = Number.parseInt(id.slice('aastra-cust-'.length), 10);
    try {
      const upstream = await backendFetch(uid, `${AASTRA_BACKEND_URL}/api/customers/${numId}`, {
        method: 'DELETE',
      });
      if (!upstream.ok) {
        const err = (await upstream.json().catch(() => ({}))) as { detail?: string };
        res.status(upstream.status).json({ error: err.detail || 'Could not delete customer.' });
        return;
      }
      res.json({ ok: true });
      return;
    } catch {
      res.status(502).json({ error: 'AASTRA backend is unreachable.' });
      return;
    }
  }

  if (id.startsWith('aastra-sup-')) {

    res.status(400).json({
      error: 'Suppliers linked to inventory or purchases stay listed while those records exist.',
    });
    return;
  }

  const idx = db.parties.findIndex((p) => p.id === id && p.ownerId === uid);
  if (idx === -1) {
    res.status(404).json({ error: 'Contact not found.' });
    return;
  }
  db.parties.splice(idx, 1);
  saveDb(db);
  res.json({ ok: true });
});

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
    res.status(400).json({ error: 'Enter a product name (at least 2 characters).' });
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
      const created = (await upstream.json()) as {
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
      };
      res.status(201).json({
        item: {
          id: `aastra-inv-${created.id}`,
          ownerId: uid,
          sku: created.sku,
          name: created.name,
          category: created.category,
          stock: created.quantity,
          unit: created.unit,
          unitCost: created.unit_cost,
          reorderAt: created.reorder_threshold,
          unitPrice: created.selling_price,
          supplier: created.supplier_name,
        },
      });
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
      const updated = (await upstream.json()) as {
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
      };
      res.json({
        item: {
          id,
          ownerId: uid,
          sku: updated.sku,
          name: updated.name,
          category: updated.category,
          stock: updated.quantity,
          unit: updated.unit,
          unitCost: updated.unit_cost,
          reorderAt: updated.reorder_threshold,
          unitPrice: updated.selling_price,
          supplier: updated.supplier_name,
        },
      });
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
// PYTHON AASTRA BACKEND AUTO-START SUPERVISOR (1-Command DX!)
// ============================================================================
let pythonBackendProc: ChildProcess | null = null;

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

  const stopChild = () => {
    if (pythonBackendProc && !pythonBackendProc.killed) {
      pythonBackendProc.kill('SIGTERM');
    }
  };
  process.once('SIGINT', () => {
    stopChild();
    process.exit(0);
  });
  process.once('SIGTERM', () => {
    stopChild();
    process.exit(0);
  });
  process.once('exit', stopChild);

  for (let attempt = 0; attempt < 25; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 400));
    if (await isPythonBackendHealthy()) {
      console.log(`[aastra] Python AASTRA backend is live at ${AASTRA_BACKEND_URL}`);
      return;
    }
  }
  console.warn(`[aastra] Python backend did not become healthy in time; website will keep retrying on requests.`);
}

// ============================================================================
// SERVER BOOTSTRAP (Vite Middleware in Dev, Static `dist/` in Production)
// ============================================================================
async function startServer() {
  await ensurePythonBackendRunning();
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
