import test from 'node:test';
import assert from 'node:assert/strict';
import {
  analyzeInvoiceIssues,
  applyApprovedAction,
  computeAccountingTotals,
  computeAccountSummary,
  formatCurrency,
  getLowStockItems,
  matchVoiceIntent,
  validateWalkthroughRequest,
  type AastraWorkspaceState,
  type InvoiceLineItem,
} from './aastraEngine';
import { resolveLoginIdentifier, sanitizeSku, sanitizeUsername } from './validation';

const FIXTURE_WORKSPACE_STATE: AastraWorkspaceState = {
  lastSearchQuery: null,
  inventory: [
    {
      id: 'inv-1',
      sku: 'SKU-OIL-01',
      name: 'Cold-Pressed Mustard Oil (15L)',
      category: 'Pantry',
      stock: 6,
      reorderAt: 10,
      unitPrice: 1340,
      supplier: 'Metro Traders',
    },
    {
      id: 'inv-2',
      sku: 'SKU-COF-04',
      name: 'Single-Origin Roast Beans (1kg)',
      category: 'Beverage',
      stock: 28,
      reorderAt: 12,
      unitPrice: 680,
      supplier: 'Malabar Roasters',
    },
    {
      id: 'inv-3',
      sku: 'SKU-FLT-09',
      name: 'Brass Coffee Filter Set',
      category: 'Hardware',
      stock: 4,
      reorderAt: 8,
      unitPrice: 390,
      supplier: 'Kaveri Wholesale',
    },
    {
      id: 'inv-4',
      sku: 'SKU-JAR-12',
      name: 'Borosilicate Storage Jars (6-pk)',
      category: 'Packaging',
      stock: 19,
      reorderAt: 6,
      unitPrice: 540,
      supplier: 'Bharat Supply',
    },
  ],
  ledger: [
    {
      id: 'tx-101',
      date: '18 Dec',
      description: 'Counter sales summary — Morning shift',
      category: 'Sale',
      amount: 18400,
      source: 'Voice',
    },
    {
      id: 'tx-102',
      date: '17 Dec',
      description: 'Malabar Roasters — Bean restock',
      category: 'Purchase',
      amount: 13600,
      source: 'Invoice OCR',
    },
    {
      id: 'tx-103',
      date: '16 Dec',
      description: 'Retail order — Greenleaf Bakery',
      category: 'Sale',
      amount: 9250,
      source: 'Manual',
    },
  ],
  messages: [
    {
      id: 'msg-1',
      channel: 'email',
      sender: 'Metro Traders',
      subject: 'Friday oil delivery slot',
      preview: 'Confirming if you need 40 tins of Mustard Oil at Rs. 1,340 each.',
      time: '10:14 AM',
      status: 'Needs reply',
    },
  ],
};

const FIXTURE_INVOICE_LINES: InvoiceLineItem[] = [
  {
    id: 'line-1',
    sku: 'SKU-OIL-01',
    description: 'Cold-Pressed Mustard Oil (15L)',
    qty: 8,
    unitPrice: 1340,
    statedTotal: 11360,
  },
  {
    id: 'line-2',
    sku: 'SKU-JAR-12',
    description: 'Borosilicate Storage Jars (6-pk)',
    qty: 10,
    unitPrice: 540,
    statedTotal: 5400,
  },
  {
    id: 'line-3',
    sku: 'SKU-OIL-01',
    description: 'Cold-Pressed Mustard Oil (15L)',
    qty: 2,
    unitPrice: 1340,
    statedTotal: 2680,
  },
  {
    id: 'line-4',
    sku: 'SKU-FLT-09',
    description: 'Brass Coffee Filter Set',
    qty: 5,
    unitPrice: 424,
    statedTotal: 2120,
  },
];

test('formatCurrency always formats in Rs. (NPR) without Indian rupee symbol', () => {
  assert.equal(formatCurrency(2400), 'Rs. 2,400');
  assert.equal(formatCurrency(18.5), 'Rs. 18.5');
  assert.equal(formatCurrency(-500), '-Rs. 500');
  assert.ok(!formatCurrency(12345).includes('\u20b9'));
});

test('getLowStockItems returns only items at or below reorder threshold', () => {
  const low = getLowStockItems(FIXTURE_WORKSPACE_STATE.inventory);
  assert.equal(low.length, 2);
  assert.deepEqual(
    low.map((i) => i.sku),
    ['SKU-OIL-01', 'SKU-FLT-09']
  );
});

test('record_sale intent enforces permission gate and updates ledger and stock when approved', () => {
  const result = matchVoiceIntent('Record a Rs. 14,500 counter sale', FIXTURE_WORKSPACE_STATE, 'act-99');
  assert.equal(result.intent, 'record_sale');
  assert.ok(result.pendingAction);
  assert.equal(result.pendingAction.requiresPermission, true);
  assert.equal(result.pendingAction.payload.amount, 14500);

  const { nextState } = applyApprovedAction(FIXTURE_WORKSPACE_STATE, result.pendingAction, 'Today');
  assert.equal(nextState.ledger.length, FIXTURE_WORKSPACE_STATE.ledger.length + 1);
  assert.equal(nextState.ledger[0].amount, 14500);
  assert.equal(nextState.inventory[0].stock, FIXTURE_WORKSPACE_STATE.inventory[0].stock - 2);
});

test('voice parser distinguishes Sales Return, Purchase Return, Purchase, Expense, and Other Income', () => {
  const sr = matchVoiceIntent('Record 1200 sales return from Ravi', FIXTURE_WORKSPACE_STATE, 'a1');
  assert.equal(sr.pendingAction?.payload.category, 'Sales Return');
  assert.equal(sr.pendingAction?.payload.amount, 1200);

  const pr = matchVoiceIntent('Log 2500 purchase return to Kaveri', FIXTURE_WORKSPACE_STATE, 'a2');
  assert.equal(pr.pendingAction?.payload.category, 'Purchase Return');
  assert.equal(pr.pendingAction?.payload.amount, 2500);

  const ex = matchVoiceIntent('Add 650 electricity expense', FIXTURE_WORKSPACE_STATE, 'a3');
  assert.equal(ex.pendingAction?.payload.category, 'Expense');
  assert.equal(ex.pendingAction?.payload.amount, 650);

  const oi = matchVoiceIntent('Log 1500 other income rebate', FIXTURE_WORKSPACE_STATE, 'a4');
  assert.equal(oi.pendingAction?.payload.category, 'Other Income');
  assert.equal(oi.pendingAction?.payload.amount, 1500);
});

test('computeAccountingTotals calculates net sales, net purchases, gross profit, and cash flow', () => {
  const totals = computeAccountingTotals([
    { id: '1', date: 'Today', description: 'Sales', category: 'Sale', amount: 20000, source: 'Voice' },
    { id: '2', date: 'Today', description: 'Return', category: 'Sales Return', amount: 2000, source: 'Manual' },
    { id: '3', date: 'Today', description: 'Stock', category: 'Purchase', amount: 10000, source: 'Manual' },
    { id: '4', date: 'Today', description: 'Debit note', category: 'Purchase Return', amount: 1500, source: 'Manual' },
    { id: '5', date: 'Today', description: 'Power', category: 'Expense', amount: 500, source: 'Manual' },
    { id: '6', date: 'Today', description: 'Cashback', category: 'Other Income', amount: 1000, source: 'Manual' },
  ]);
  assert.equal(totals.netSales, 18000);
  assert.equal(totals.netPurchases, 8500);
  assert.equal(totals.grossProfit, 9500);
  assert.equal(totals.totalInflow, 22500);
  assert.equal(totals.totalOutflow, 12500);
  assert.equal(totals.netCashFlow, 10000);
});

test('draft_email marks matching Email message as Sent upon approval', () => {
  const result = matchVoiceIntent('Draft email reply to Metro Traders', FIXTURE_WORKSPACE_STATE, 'act-em');
  assert.equal(result.intent, 'draft_email');
  assert.ok(result.pendingAction);

  const { nextState } = applyApprovedAction(FIXTURE_WORKSPACE_STATE, result.pendingAction, 'Today');
  const metroMsg = nextState.messages.find((m) => m.sender === 'Metro Traders');
  assert.equal(metroMsg?.status, 'Sent');
});

test('analyzeInvoiceIssues detects math mismatch and duplicate SKU accurately', () => {
  const analysis = analyzeInvoiceIssues(FIXTURE_INVOICE_LINES);
  assert.equal(analysis.issues.length, 2);
  assert.equal(analysis.issues[0].kind, 'math_mismatch');
  assert.equal(analysis.issues[0].deltaAmount, 640);
  assert.equal(analysis.issues[1].kind, 'duplicate_sku');
  assert.equal(analysis.totalDiscrepancy, 3320);
  assert.equal(analysis.verifiedGrandTotal, 18240);
});

test('computeAccountSummary computes sales, purchases, and net balance', () => {
  const summary = computeAccountSummary(FIXTURE_WORKSPACE_STATE.ledger);
  assert.equal(summary.totalSales, 27650);
  assert.equal(summary.totalPurchases, 13600);
  assert.equal(summary.netBalance, 14050);
});

test('validateWalkthroughRequest rejects invalid emails and empty fields, accepts valid payload', () => {
  const invalid = validateWalkthroughRequest({
    name: 'A',
    businessName: '',
    email: 'not-an-email',
    businessType: '',
  });
  assert.equal(invalid.valid, false);
  assert.ok(invalid.errors.name);
  assert.ok(invalid.errors.businessName);
  assert.ok(invalid.errors.email);
  assert.ok(invalid.errors.businessType);

  const valid = validateWalkthroughRequest({
    name: 'Arjun Nair',
    businessName: 'Malabar Store',
    email: 'arjun@malabarstore.in',
    businessType: 'Retail Shop',
  });
  assert.equal(valid.valid, true);
  assert.deepEqual(valid.errors, {});
});

test('resolveLoginIdentifier normalizes business usernames and emails safely', () => {
  const byUser = resolveLoginIdentifier('Malabar_Store');
  assert.equal(byUser.valid, true);
  assert.equal(byUser.username, 'malabar_store');
  assert.equal(byUser.email, 'malabar_store@business.aastra.app');

  const byEmail = resolveLoginIdentifier('Owner@Company.in');
  assert.equal(byEmail.valid, true);
  assert.equal(byEmail.email, 'owner@company.in');

  const badUser = resolveLoginIdentifier('a');
  assert.equal(badUser.valid, false);
  const badEmail = resolveLoginIdentifier('bad@email');
  assert.equal(badEmail.valid, false);
});

test('sanitizers enforce blueprint character and length invariants', () => {
  assert.equal(sanitizeSku('sku oil 01!!'), 'SKU-OIL-01');
  assert.equal(sanitizeUsername('My Big Shop!!'), 'my-big-shop');
  assert.equal(sanitizeUsername('a'), 'my-business');
});

test('wake-word natural command "Aastra Ram bought 3 packets of biscuits from us" parses party, qty, and Sale', () => {
  const withStock = {
    ...FIXTURE_WORKSPACE_STATE,
    inventory: [
      {
        id: 'b1',
        sku: 'SKU-BIS-01',
        name: 'Butter Biscuits Packet',
        category: 'Snacks',
        stock: 42,
        reorderAt: 10,
        unitPrice: 30,
        supplier: 'Metro Traders',
      },
      ...FIXTURE_WORKSPACE_STATE.inventory,
    ],
  };

  const res = matchVoiceIntent('Aastra Ram bought 3 packets of biscuits from us', withStock, 'act-bis');
  assert.equal(res.wakeWordDetected, true);
  assert.equal(res.intent, 'record_sale');
  assert.equal(res.pendingAction?.payload.category, 'Sale');
  assert.equal(res.pendingAction?.payload.partyName, 'Ram');
  assert.equal(res.pendingAction?.payload.amount, 90);
  assert.equal(res.pendingAction?.payload.units, 3);
});

test('natural retailer purchase, sales return, and favorite party commands parse accurately', () => {
  const pur = matchVoiceIntent(
    'Aastra we bought 10 boxes of tea from Metro Traders for 4500',
    FIXTURE_WORKSPACE_STATE,
    'act-p1'
  );
  assert.equal(pur.pendingAction?.payload.category, 'Purchase');
  assert.equal(pur.pendingAction?.payload.partyName, 'Metro Traders');
  assert.equal(pur.pendingAction?.payload.amount, 4500);

  const ret = matchVoiceIntent(
    'Aastra Ram returned 1 packet of biscuits',
    FIXTURE_WORKSPACE_STATE,
    'act-r1'
  );
  assert.equal(ret.pendingAction?.payload.category, 'Sales Return');
  assert.equal(ret.pendingAction?.payload.partyName, 'Ram');

  const fav = matchVoiceIntent('Aastra mark Ram as favorite', FIXTURE_WORKSPACE_STATE, 'act-f1');
  assert.equal(fav.intent, 'favorite_party');
  assert.equal(fav.pendingAction?.payload.partyName, 'Ram');
  const { nextState } = applyApprovedAction(FIXTURE_WORKSPACE_STATE, fav.pendingAction!, 'Today');
  assert.equal(nextState.parties?.[0].name, 'Ram');
  assert.equal(nextState.parties?.[0].isFavorite, true);
});

test('credit sales, payments and paise stay separate in cash flow and revenue', () => {
  const common = { date: '2026-12-19', source: 'Manual' as const, description: 'Test' };
  const totals = computeAccountingTotals([
    { ...common, id: '1', category: 'Sale', amount: 9.75, paidAmount: 2.50 },
    { ...common, id: '2', category: 'Sale', amount: 3.00, paidAmount: 0 },
    { ...common, id: '3', category: 'Other Income', isPayment: true, amount: 1.01 },
    { ...common, id: '4', category: 'Expense', amount: 0.01 },
  ]);
  assert.equal(totals.grossSales, 12.75);
  assert.equal(totals.otherIncome, 0);
  assert.equal(totals.totalInflow, 3.51);
  assert.equal(totals.netCashFlow, 3.50);
});

test('COGS-aware estimated profit separates stock purchases from operating expenses', () => {
  const common = { date: '2026-12-20', source: 'Manual' as const, description: 'Test' };
  const totals = computeAccountingTotals([
    { ...common, id: '1', category: 'Sale', amount: 1200, paidAmount: 500, cogs: 950 },
    { ...common, id: '2', category: 'Purchase', amount: 2000, paidAmount: 2000 },
    { ...common, id: '3', category: 'Expense', amount: 100, paidAmount: 100 },
    { ...common, id: '4', category: 'Other Income', isPayment: true, amount: 400, paidAmount: 400 },
  ]);
  assert.equal(totals.netSales, 1200);
  assert.equal(totals.cogs, 950);
  assert.equal(totals.estimatedProfit, 150); // 1200 - 950 - 100 (purchase excluded from profit)
  assert.equal(totals.netCashFlow, -1200); // (500 + 400) - (2000 + 100)
});

test('sales return reverses both net sales and COGS with exact paisa precision', () => {
  const common = { date: '2026-12-20', source: 'Manual' as const, description: 'Test' };
  const totals = computeAccountingTotals([
    { ...common, id: '1', category: 'Sale', amount: 250.5, paidAmount: 250.5, cogs: 180.25 },
    { ...common, id: '2', category: 'Sales Return', amount: 50.25, paidAmount: 50.25, cogs: 36.1 },
    { ...common, id: '3', category: 'Purchase Return', amount: 40.0, paidAmount: 40.0 },
  ]);
  assert.equal(totals.netSales, 200.25);
  assert.equal(totals.cogs, 144.15);
  assert.equal(totals.estimatedProfit, 56.1); // 200.25 - 144.15
  assert.equal(totals.netCashFlow, 240.25); // (250.5 + 40.0) - 50.25
});
