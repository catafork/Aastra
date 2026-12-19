/**
 * ============================================================================
 * AASTRA Backend Server (Express + TypeScript)
 * ============================================================================
 *
 * ARCHITECTURE OVERVIEW FOR BACKEND DEVELOPERS:
 * - Runtime: Node.js + Express 4 (serves API routes under `/api/*` and mounts
 *   Vite middleware in development, or static `dist/` assets in production).
 * - Storage (SWAP THIS FOR PROD): Currently persists state atomically to
 *   `./data/aastra-store.json` so local/hackathon builds run with zero setup.
 *   TODO (Backend): Replace `loadDb()` / `saveDb()` with SQLite (better-sqlite3)
 *   or PostgreSQL (Drizzle / Prisma). Every table maps 1:1 to `DatabaseState`.
 * - Auth & Sessions:
 *   - Uses Node `crypto.scryptSync` + per-user random salt + `timingSafeEqual`.
 *   - Session tokens are 32-byte random values hashed with SHA-256 on disk.
 *   - Sent via `HttpOnly; Secure; SameSite=None; Partitioned` cookie AND
 *     returned in JSON for the frontend's in-memory `Authorization: Bearer`
 *     header (keeps embedded iframe sessions working reliably).
 *   TODO (Backend): Move sessions & auth rate limiting to Redis for horizontal
 *   scaling, and enforce HTTPS + stricter cookie policies on your target domain.
 * - Voice / AI Integration Point:
 *   - Currently, voice transcription runs client-side via Web Speech API and
 *     intent parsing runs deterministically in `src/utils/aastraEngine.ts`.
 *   TODO (Backend): Add `POST /api/voice/parse` to forward raw audio/transcripts
 *   to your local Whisper + LLM/parser model so all command logic executes on
 *   the business owner's local machine or private server.
 * ============================================================================
 */

import express, { type Request, type Response, type NextFunction } from 'express';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import dotenv from 'dotenv';
import { createServer as createViteServer } from 'vite';

dotenv.config();

const PORT = Number(process.env.PORT || 3000);
const IS_PROD = process.env.NODE_ENV === 'production';

// Data file path strictly confined inside `./data` to prevent path traversal.
// TODO (Backend): Swap this path for `DATABASE_URL` when migrating to SQLite/Postgres.
const DATA_DIR = path.resolve(process.cwd(), 'data');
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
    return emptyDb();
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

function setSessionCookie(res: Response, token: string): void {
  res.setHeader(
    'Set-Cookie',
    `${SESSION_COOKIE}=${encodeURIComponent(token)}; Path=/; HttpOnly; Secure; SameSite=None; Partitioned; Max-Age=${Math.floor(SESSION_TTL_MS / 1000)}`
  );
}

function clearSessionCookie(res: Response): void {
  res.setHeader(
    'Set-Cookie',
    `${SESSION_COOKIE}=; Path=/; HttpOnly; Secure; SameSite=None; Partitioned; Max-Age=0`
  );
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
  setSessionCookie(res, token);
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
  setSessionCookie(res, token);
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
  clearSessionCookie(res);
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
 * Returns all records scoped to the logged-in business owner.
 * TODO (Backend): Add pagination / date-range filters (`?from=&to=`) once
 * ledger tables grow large.
 */
app.get('/api/workspace', requireAuth, (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const inventory = db.inventory.filter((item) => item.ownerId === uid);
  const ledger = db.ledger
    .filter((entry) => entry.ownerId === uid)
    .sort((a, b) => b.createdAt - a.createdAt);
  const parties = db.parties
    .filter((party) => party.ownerId === uid)
    .sort((a, b) => Number(b.isFavorite) - Number(a.isFavorite) || a.name.localeCompare(b.name));
  res.json({ inventory, ledger, parties });
});

// ============================================================================
// LEDGER CRUD
// ============================================================================

app.post('/api/ledger', requireAuth, (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const description = clampText(req.body?.description, 200);
  const category = clampText(req.body?.category, 40);
  const amount = clampNumber(req.body?.amount, 0.01, 100_000_000);
  const sourceRaw = clampText(req.body?.source, 30);
  const source = VALID_SOURCES.has(sourceRaw) ? sourceRaw : 'Manual';
  const partyName = clampText(req.body?.partyName, 80);
  const partyRoleRaw = clampText(req.body?.partyRole, 20);
  const dateLabel =
    clampText(req.body?.date, 30) ||
    new Date().toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });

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

  const record: LedgerRecord = {
    id: safeId('tx'),
    ownerId: uid,
    date: dateLabel,
    description,
    category,
    amount,
    source,
    ...(partyName ? { partyName } : {}),
    createdAt: Date.now(),
  };
  db.ledger.push(record);

  // Auto-create Party record if a named Customer/Retailer was spoken or entered
  // so the owner can immediately star them as a Favorite.
  let upsertedParty: PartyRecord | null = null;
  if (partyName.length >= 2) {
    const existing = db.parties.find(
      (p) => p.ownerId === uid && p.name.toLowerCase() === partyName.toLowerCase()
    );
    if (!existing) {
      const inferredRole: 'Customer' | 'Retailer' = VALID_PARTY_ROLES.has(partyRoleRaw)
        ? (partyRoleRaw as 'Customer' | 'Retailer')
        : category === 'Purchase' || category === 'Purchase Return'
          ? 'Retailer'
          : 'Customer';
      upsertedParty = {
        id: safeId('pty'),
        ownerId: uid,
        name: partyName,
        role: inferredRole,
        phone: '',
        note: 'Added from ledger entry',
        isFavorite: false,
        createdAt: new Date().toISOString(),
      };
      db.parties.push(upsertedParty);
    }
  }

  saveDb(db);
  res.status(201).json({ entry: record, party: upsertedParty });
});

app.delete('/api/ledger/:id', requireAuth, (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const id = String(req.params.id || '');
  const idx = db.ledger.findIndex((r) => r.id === id && r.ownerId === uid);
  if (idx === -1) {
    res.status(404).json({ error: 'Entry not found.' });
    return;
  }
  db.ledger.splice(idx, 1);
  saveDb(db);
  res.json({ ok: true });
});

// ============================================================================
// PARTIES (CUSTOMERS & RETAILERS WITH FAVORITE TAG)
// ============================================================================

/** Create a new Customer or Retailer contact (or return existing if duplicate name). */
app.post('/api/parties', requireAuth, (req: AuthedRequest, res: Response) => {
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

  const existing = db.parties.find(
    (p) => p.ownerId === uid && p.name.toLowerCase() === name.toLowerCase()
  );
  if (existing) {
    if (req.body?.isFavorite !== undefined) existing.isFavorite = isFavorite;
    if (phone) existing.phone = phone;
    if (note) existing.note = note;
    existing.role = role;
    saveDb(db);
    res.json({ party: existing });
    return;
  }

  const party: PartyRecord = {
    id: safeId('pty'),
    ownerId: uid,
    name,
    role,
    phone,
    note,
    isFavorite,
    createdAt: new Date().toISOString(),
  };
  db.parties.push(party);
  saveDb(db);
  res.status(201).json({ party });
});

/** Toggle favorite star or update customer/retailer details. */
app.patch('/api/parties/:id', requireAuth, (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const id = String(req.params.id || '');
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

app.delete('/api/parties/:id', requireAuth, (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const id = String(req.params.id || '');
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
// INVENTORY CRUD
// ============================================================================

app.post('/api/inventory', requireAuth, (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const name = clampText(req.body?.name, 120);
  const rawSku = clampText(req.body?.sku, 32)
    .toUpperCase()
    .replace(/\s+/g, '-')
    .replace(/[^A-Z0-9_-]/g, '');
  const sku = SKU_RE.test(rawSku)
    ? rawSku
    : `SKU-${crypto.randomBytes(3).toString('hex').toUpperCase()}`;
  const category = clampText(req.body?.category, 50) || 'General';
  const supplier = clampText(req.body?.supplier, 100) || 'Local Supplier';
  const stock = clampNumber(req.body?.stock ?? 0, 0, 1_000_000);
  const reorderAt = clampNumber(req.body?.reorderAt ?? 5, 0, 1_000_000);
  const unitPrice = clampNumber(req.body?.unitPrice ?? 0, 0, 100_000_000);

  if (name.length < 2) {
    res.status(400).json({ error: 'Enter a product name.' });
    return;
  }
  if (stock === null || reorderAt === null || unitPrice === null) {
    res.status(400).json({ error: 'Enter valid numeric stock and price values.' });
    return;
  }

  const record: InventoryRecord = {
    id: safeId('inv'),
    ownerId: uid,
    sku,
    name,
    category,
    stock: Math.round(stock),
    reorderAt: Math.round(reorderAt),
    unitPrice,
    supplier,
  };
  db.inventory.push(record);
  saveDb(db);
  res.status(201).json({ item: record });
});

app.patch('/api/inventory/:id', requireAuth, (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const id = String(req.params.id || '');
  const item = db.inventory.find((r) => r.id === id && r.ownerId === uid);
  if (!item) {
    res.status(404).json({ error: 'Item not found.' });
    return;
  }
  const stock = clampNumber(req.body?.stock, 0, 1_000_000);
  if (stock === null) {
    res.status(400).json({ error: 'Stock must be a non-negative number.' });
    return;
  }
  item.stock = Math.round(stock);
  saveDb(db);
  res.json({ item });
});

app.delete('/api/inventory/:id', requireAuth, (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const id = String(req.params.id || '');
  const idx = db.inventory.findIndex((r) => r.id === id && r.ownerId === uid);
  if (idx === -1) {
    res.status(404).json({ error: 'Item not found.' });
    return;
  }
  db.inventory.splice(idx, 1);
  saveDb(db);
  res.json({ ok: true });
});

// ============================================================================
// STARTER DATA SEEDER (Only triggered explicitly when a user clicks the button)
// ============================================================================

app.post('/api/starter', requireAuth, (req: AuthedRequest, res: Response) => {
  const uid = req.currentUser!.id;
  const hasExisting =
    db.ledger.some((r) => r.ownerId === uid) || db.inventory.some((r) => r.ownerId === uid);
  if (hasExisting) {
    res.json({ ok: true, message: 'Records already exist.' });
    return;
  }
  const baseTs = Date.now();
  const nowIso = new Date().toISOString();

  db.inventory.push(
    {
      id: safeId('inv'),
      ownerId: uid,
      sku: 'SKU-BIS-01',
      name: 'Butter Biscuits Packet',
      category: 'Snacks',
      stock: 42,
      reorderAt: 10,
      unitPrice: 30,
      supplier: 'Metro Traders',
    },
    {
      id: safeId('inv'),
      ownerId: uid,
      sku: 'SKU-OIL-01',
      name: 'Cold-Pressed Mustard Oil (15L)',
      category: 'Pantry',
      stock: 6,
      reorderAt: 10,
      unitPrice: 1340,
      supplier: 'Metro Traders',
    },
    {
      id: safeId('inv'),
      ownerId: uid,
      sku: 'SKU-COF-04',
      name: 'Single-Origin Roast Beans (1kg)',
      category: 'Beverage',
      stock: 28,
      reorderAt: 12,
      unitPrice: 680,
      supplier: 'Malabar Roasters',
    },
    {
      id: safeId('inv'),
      ownerId: uid,
      sku: 'SKU-FLT-09',
      name: 'Brass Coffee Filter Set',
      category: 'Hardware',
      stock: 4,
      reorderAt: 8,
      unitPrice: 390,
      supplier: 'Kaveri Wholesale',
    }
  );

  db.parties.push(
    {
      id: safeId('pty'),
      ownerId: uid,
      name: 'Ram',
      role: 'Customer',
      phone: '',
      note: 'Regular morning buyer',
      isFavorite: true,
      createdAt: nowIso,
    },
    {
      id: safeId('pty'),
      ownerId: uid,
      name: 'Priya',
      role: 'Customer',
      phone: '',
      note: 'Monthly grocery orders',
      isFavorite: false,
      createdAt: nowIso,
    },
    {
      id: safeId('pty'),
      ownerId: uid,
      name: 'Metro Traders',
      role: 'Retailer',
      phone: '',
      note: 'Primary pantry distributor',
      isFavorite: true,
      createdAt: nowIso,
    },
    {
      id: safeId('pty'),
      ownerId: uid,
      name: 'Malabar Roasters',
      role: 'Retailer',
      phone: '',
      note: 'Coffee beans supplier',
      isFavorite: false,
      createdAt: nowIso,
    },
    {
      id: safeId('pty'),
      ownerId: uid,
      name: 'Kaveri Wholesale',
      role: 'Retailer',
      phone: '',
      note: 'Hardware & filters',
      isFavorite: false,
      createdAt: nowIso,
    }
  );

  db.ledger.push(
    {
      id: safeId('tx'),
      ownerId: uid,
      date: 'Today',
      description: 'Counter sales — Morning shift',
      category: 'Sale',
      amount: 24500,
      source: 'Voice',
      partyName: 'Ram',
      createdAt: baseTs - 1000,
    },
    {
      id: safeId('tx'),
      ownerId: uid,
      date: 'Today',
      description: 'Damaged jar refund — Customer',
      category: 'Sales Return',
      amount: 1080,
      source: 'Manual',
      partyName: 'Priya',
      createdAt: baseTs - 2000,
    },
    {
      id: safeId('tx'),
      ownerId: uid,
      date: 'Yesterday',
      description: 'Malabar Roasters — Bean restock',
      category: 'Purchase',
      amount: 13600,
      source: 'Invoice OCR',
      partyName: 'Malabar Roasters',
      createdAt: baseTs - 3000,
    },
    {
      id: safeId('tx'),
      ownerId: uid,
      date: 'Yesterday',
      description: 'Returned cracked filter pack — Kaveri',
      category: 'Purchase Return',
      amount: 1560,
      source: 'Manual',
      partyName: 'Kaveri Wholesale',
      createdAt: baseTs - 4000,
    },
    {
      id: safeId('tx'),
      ownerId: uid,
      date: '17 Dec',
      description: 'Shop electricity bill',
      category: 'Expense',
      amount: 2400,
      source: 'Manual',
      createdAt: baseTs - 5000,
    }
  );

  saveDb(db);
  res.status(201).json({ ok: true });
});

// ============================================================================
// SERVER BOOTSTRAP (Vite Middleware in Dev, Static `dist/` in Production)
// ============================================================================
async function startServer() {
  if (!IS_PROD) {
    const vite = await createViteServer({
      server: { middlewareMode: true },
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

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`AASTRA server running on http://0.0.0.0:${PORT}`);
  });
}

void startServer();
