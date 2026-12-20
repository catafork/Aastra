import test from 'node:test';
import assert from 'node:assert/strict';
import {
  computeAccountingTotals,
  formatCurrency,
  getLowStockItems,
  isCashInflowCategory,
  matchVoiceIntent,
} from './aastraEngine.ts';
import { INITIAL_WORKSPACE_STATE } from '../data/seedData.ts';

test('getLowStockItems returns only items at or below reorder threshold', () => {
  const low = getLowStockItems(INITIAL_WORKSPACE_STATE.inventory);
  assert.deepEqual(
    low.map((i) => i.sku),
    ['TEA-500', 'SUG-1KG']
  );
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

test('isCashInflowCategory and formatCurrency behave consistently', () => {
  assert.equal(isCashInflowCategory('Sale'), true);
  assert.equal(isCashInflowCategory('Purchase Return'), true);
  assert.equal(isCashInflowCategory('Other Income'), true);
  assert.equal(isCashInflowCategory('Sales Return'), false);
  assert.equal(isCashInflowCategory('Purchase'), false);
  assert.equal(isCashInflowCategory('Expense'), false);
  assert.equal(formatCurrency(14500), '₹14,500');
  assert.equal(formatCurrency(-250), '−₹250');
});

test('wake-word sale command parses party, matched inventory item, qty, and total', () => {
  const res = matchVoiceIntent(
    'Aastra Ram bought 3 packets of biscuits from us',
    INITIAL_WORKSPACE_STATE,
    'act-bis'
  );
  assert.equal(res.wakeWordDetected, true);
  assert.equal(res.pendingAction?.intent, 'record_sale');
  assert.equal(res.pendingAction?.payload.category, 'Sale');
  assert.equal(res.pendingAction?.payload.partyName, 'Ram');
  assert.equal(res.pendingAction?.payload.amount, 90);
  assert.equal(res.pendingAction?.payload.units, 3);
});

test('voice parser distinguishes returns, purchases, expenses, income, favorites, and stock checks', () => {
  const sr = matchVoiceIntent('Aastra Ram returned biscuits worth 90', INITIAL_WORKSPACE_STATE, 'a1');
  assert.equal(sr.pendingAction?.payload.category, 'Sales Return');
  assert.equal(sr.pendingAction?.payload.amount, 90);

  const pr = matchVoiceIntent(
    'Aastra returned 600 of damaged cartons to Metro Traders',
    INITIAL_WORKSPACE_STATE,
    'a2'
  );
  assert.equal(pr.pendingAction?.payload.category, 'Purchase Return');
  assert.equal(pr.pendingAction?.payload.amount, 600);
  assert.equal(pr.pendingAction?.payload.partyName, 'Metro Traders');

  const pur = matchVoiceIntent(
    'Aastra bought 4500 of sugar sacks from Metro Traders',
    INITIAL_WORKSPACE_STATE,
    'a3'
  );
  assert.equal(pur.pendingAction?.payload.category, 'Purchase');
  assert.equal(pur.pendingAction?.payload.amount, 4500);

  const exp = matchVoiceIntent('Aastra paid 2400 for electricity bill', INITIAL_WORKSPACE_STATE, 'a4');
  assert.equal(exp.pendingAction?.payload.category, 'Expense');
  assert.equal(exp.pendingAction?.payload.amount, 2400);

  const oi = matchVoiceIntent('Aastra received 750 as commission income', INITIAL_WORKSPACE_STATE, 'a5');
  assert.equal(oi.pendingAction?.payload.category, 'Other Income');
  assert.equal(oi.pendingAction?.payload.amount, 750);

  const fav = matchVoiceIntent('Aastra mark Ram as favorite', INITIAL_WORKSPACE_STATE, 'a6');
  assert.equal(fav.pendingAction?.intent, 'favorite_party');
  assert.equal(fav.pendingAction?.payload.partyName, 'Ram');

  const stock = matchVoiceIntent('Aastra check low stock items', INITIAL_WORKSPACE_STATE, 'a7');
  assert.equal(stock.pendingAction, null);
  assert.match(stock.assistantReply, /2 items running low/i);
});

test('purchase commands capture the stock item, quantity, and paid amount', () => {
  const biscuits = matchVoiceIntent(
    'Aastra bought 20 packets of biscuits for 600 from Metro Traders',
    INITIAL_WORKSPACE_STATE,
    'pur-1'
  );
  assert.equal(biscuits.pendingAction?.intent, 'record_purchase');
  assert.equal(biscuits.pendingAction?.payload.category, 'Purchase');
  assert.equal(biscuits.pendingAction?.payload.amount, 600);
  assert.equal(biscuits.pendingAction?.payload.units, 20);
  assert.equal(biscuits.pendingAction?.payload.sku, 'BIS-200');
  assert.equal(biscuits.pendingAction?.payload.itemName, 'Butter Biscuits');
  assert.equal(biscuits.pendingAction?.payload.partyName, 'Metro Traders');

  const restock = matchVoiceIntent(
    'Aastra restock coffee beans for 2800 from Kaveri Wholesale',
    INITIAL_WORKSPACE_STATE,
    'pur-2'
  );
  assert.equal(restock.pendingAction?.payload.amount, 2800);
  assert.equal(restock.pendingAction?.payload.itemName, 'Roast Coffee Beans');
  assert.equal(restock.pendingAction?.payload.sku, 'COF-250');

  const newItem = matchVoiceIntent(
    'Aastra purchased 12 packets of Maggi noodles for 240 from Metro Traders',
    INITIAL_WORKSPACE_STATE,
    'pur-3'
  );
  assert.equal(newItem.pendingAction?.intent, 'record_purchase');
  assert.equal(newItem.pendingAction?.payload.amount, 240);
  assert.equal(newItem.pendingAction?.payload.units, 12);
  assert.equal(newItem.pendingAction?.payload.itemName, 'Maggi Noodles');
  assert.equal(newItem.pendingAction?.payload.sku, undefined);
});
