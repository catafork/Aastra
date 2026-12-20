export const LEDGER_CATEGORIES = [
  'Sale',
  'Sales Return',
  'Purchase',
  'Purchase Return',
  'Expense',
  'Other Income',
] as const;

export type LedgerCategory = (typeof LEDGER_CATEGORIES)[number];
export type PartyRole = 'Customer' | 'Retailer';

export interface InventoryItem {
  id: string;
  sku: string;
  name: string;
  category: string;
  stock: number;
  reorderAt: number;
  unitPrice: number;
  supplier: string;
}

export interface LedgerEntry {
  id: string;
  description: string;
  category: LedgerCategory;
  amount: number;
  source: 'Voice' | 'Invoice OCR' | 'Manual';
  date: string;
  partyName?: string;
}

export interface PartyContact {
  id: string;
  name: string;
  role: PartyRole;
  phone: string;
  note: string;
  isFavorite: boolean;
}

export interface WorkspaceState {
  inventory: InventoryItem[];
  ledger: LedgerEntry[];
  messages: unknown[];
  parties: PartyContact[];
  lastSearchQuery?: string;
}

export interface PendingAction {
  id: string;
  intent:
    | 'record_sale'
    | 'record_sales_return'
    | 'record_purchase'
    | 'record_purchase_return'
    | 'record_expense'
    | 'record_other_income'
    | 'favorite_party'
    | 'scan_invoice';
  title: string;
  summary: string;
  needsAmount?: boolean;
  payload: Record<string, string | number | undefined>;
}

export interface CommandResult {
  wakeWordDetected: boolean;
  spokenText: string;
  assistantReply: string;
  pendingAction: PendingAction | null;
}

export interface CommandGuideItem {
  id: string;
  group: 'Sales' | 'Returns' | 'Purchases' | 'Expenses & Income' | 'Favorites' | 'Stock';
  phrase: string;
  description: string;
  resultCategory: string;
}

export const COMMAND_GUIDE: CommandGuideItem[] = [
  {
    id: 'sale-1',
    group: 'Sales',
    phrase: 'Aastra Ram bought 3 packets of biscuits from us',
    description: 'Matches item price from stock, links Ram as a customer, and queues stock deduction.',
    resultCategory: 'Sale',
  },
  {
    id: 'sale-2',
    group: 'Sales',
    phrase: 'Aastra sold tea powder for 480 to Priya',
    description: 'Logs a direct named sale with exact amount ready for approval.',
    resultCategory: 'Sale',
  },
  {
    id: 'sale-3',
    group: 'Sales',
    phrase: 'Aastra record a sale of 1250 for counter groceries',
    description: 'Quickly logs a general counter sale without needing a customer name.',
    resultCategory: 'Sale',
  },
  {
    id: 'ret-1',
    group: 'Returns',
    phrase: 'Aastra Ram returned biscuits worth 90',
    description: 'Records a separate sales return so gross sales remain accurate.',
    resultCategory: 'Sales Return',
  },
  {
    id: 'ret-2',
    group: 'Returns',
    phrase: 'Aastra returned 600 of damaged cartons to Metro Traders',
    description: 'Tracks a supplier purchase return and adjusts net purchases cleanly.',
    resultCategory: 'Purchase Return',
  },
  {
    id: 'pur-1',
    group: 'Purchases',
    phrase: 'Aastra bought 4500 of sugar sacks from Metro Traders',
    description: 'Logs a supplier purchase and links Metro Traders as a retailer.',
    resultCategory: 'Purchase',
  },
  {
    id: 'pur-2',
    group: 'Purchases',
    phrase: 'Aastra restock coffee beans for 2800 from Kaveri Wholesale',
    description: 'Adds a wholesale restock bill ready for review before saving.',
    resultCategory: 'Purchase',
  },
  {
    id: 'exp-1',
    group: 'Expenses & Income',
    phrase: 'Aastra paid 2400 for electricity bill',
    description: 'Captures shop utilities and operating expenses separately from stock purchases.',
    resultCategory: 'Expense',
  },
  {
    id: 'exp-2',
    group: 'Expenses & Income',
    phrase: 'Aastra received 750 as commission income',
    description: 'Logs non-sales earnings cleanly under Other Income.',
    resultCategory: 'Other Income',
  },
  {
    id: 'fav-1',
    group: 'Favorites',
    phrase: 'Aastra mark Ram as favorite',
    description: 'Pins a repeat buyer to the top of your Parties directory.',
    resultCategory: 'Favorite Customer',
  },
  {
    id: 'fav-2',
    group: 'Favorites',
    phrase: 'Aastra star Metro Traders as favorite retailer',
    description: 'Marks a reliable wholesale supplier for quick access.',
    resultCategory: 'Favorite Retailer',
  },
  {
    id: 'stk-1',
    group: 'Stock',
    phrase: 'Aastra check low stock items',
    description: 'Reads back every product currently at or below its reorder threshold.',
    resultCategory: 'Stock Check',
  },
];

export function isCashInflowCategory(category: LedgerCategory): boolean {
  return category === 'Sale' || category === 'Purchase Return' || category === 'Other Income';
}

export function formatCurrency(value: number): string {
  const abs = Math.abs(Math.round(value));
  const formatted = abs.toLocaleString('en-IN');
  return value < 0 ? `−₹${formatted}` : `₹${formatted}`;
}

export function getLowStockItems(inventory: InventoryItem[]): InventoryItem[] {
  return inventory.filter((item) => item.stock <= item.reorderAt);
}

export function computeAccountingTotals(ledger: LedgerEntry[]) {
  let grossSales = 0;
  let salesReturns = 0;
  let grossPurchases = 0;
  let purchaseReturns = 0;
  let expenses = 0;
  let otherIncome = 0;

  for (const row of ledger) {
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
  const grossProfit = netSales - netPurchases;
  const netCashFlow = totalInflow - totalOutflow;

  return {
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
    grossProfit,
    netCashFlow,
    entryCount: ledger.length,
  };
}

function titleCase(text: string): string {
  return text
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ');
}

function extractFirstNumber(text: string): number {
  const cleaned = text.replace(/,/g, '');
  const match = cleaned.match(/(\d+(?:\.\d{1,2})?)/);
  return match ? Number(match[1]) : 0;
}

const QUANTITY_UNIT_RE =
  /\b(\d+)\s+(?:packet|packets|pack|packs|unit|units|box|boxes|kg|kgs|kilogram|kilograms|gram|grams|gm|gms|g|litre|litres|liter|liters|ltr|bag|bags|jar|jars|bottle|bottles|tin|tins|carton|cartons|sack|sacks|piece|pieces|pc|pcs|dozen)\b/i;
const MULTIPLIER_QTY_RE = /\b(\d+)\s*[x×]\s*[A-Za-z\u0900-\u097F]/i;

function extractUnits(text: string): number {
  const unitMatch = text.match(QUANTITY_UNIT_RE);
  if (unitMatch) return Math.max(1, Math.round(Number(unitMatch[1])));
  const multMatch = text.match(MULTIPLIER_QTY_RE);
  if (multMatch) return Math.max(1, Math.round(Number(multMatch[1])));
  return 0;
}

const GENERIC_STOCK_WORDS = new Set([
  'pack',
  'packs',
  'packet',
  'packets',
  'bag',
  'bags',
  'box',
  'boxes',
  'unit',
  'units',
  'bottle',
  'bottles',
  'jar',
  'jars',
  'tin',
  'tins',
  'carton',
  'cartons',
  'sack',
  'sacks',
  'piece',
  'pieces',
  'pc',
  'pcs',
  'kg',
  'kgs',
  'litre',
  'litres',
  'liter',
  'liters',
  'ltr',
  'ltrs',
  'the',
  'and',
  'for',
  'from',
  'with',
  'new',
  'item',
]);

function normalizeStockWord(word: string): string {
  return word.endsWith('s') && word.length > 4 ? word.slice(0, -1) : word;
}

function findInventoryItem(inventory: InventoryItem[], lower: string): InventoryItem | undefined {
  const textWords = new Set(
    lower
      .split(/[^a-z0-9]+/)
      .filter(Boolean)
      .map(normalizeStockWord)
  );
  return inventory.find((item) => {
    const words = item.name
      .toLowerCase()
      .split(/[^a-z0-9]+/)
      .filter((w) => w.length >= 3 && !GENERIC_STOCK_WORDS.has(w));
    return words.some((word) => textWords.has(normalizeStockWord(word)));
  });
}

function extractPurchaseItemName(body: string): string {
  let text = body.trim();
  text = text.replace(/\bfrom\s+[a-zA-Z0-9 .'-]+$/i, '').trim();
  text = text.replace(
    /^(?:i\s+)?(?:bought|purchased|purchase|restocked|restock|ordered|order|got|buy)\s+/i,
    ''
  );
  text = text.replace(
    /\s+(?:for|worth|at|cost(?:ing)?|@)\s*(?:rs\.?|₹)?\s*\d+(?:,\d{3})*(?:\.\d+)?.*$/i,
    ''
  );
  text = text
    .replace(
      /^(?:\d+(?:\.\d+)?\s*(?:packets?|packs?|units?|boxes?|kgs?|kilograms?|grams?|gms?|g|litres?|liters?|ltrs?|bags?|jars?|bottles?|tins?|cartons?|sacks?|pieces?|pcs?|dozens?)\s*(?:of\s+)?|\d+(?:\.\d+)?\s+of\s+|\d+\s*[x×]\s*)/i,
      ''
    )
    .trim();
  text = text
    .replace(/^(?:of|the|a|an)\s+/i, '')
    .replace(/[\s,.;:-]+$/g, '')
    .trim();
  if (text.length < 2) return '';
  if (/^(?:from|for|to|at|with|supplier|purchase)\b/i.test(text)) return '';
  return titleCase(text);
}

export function matchVoiceIntent(
  rawPrompt: string,
  state: WorkspaceState,
  actionId: string
): CommandResult {
  const trimmed = rawPrompt.trim();
  const wakeWordDetected = /^aastra[\s,.:-]*/i.test(trimmed);
  const body = trimmed.replace(/^aastra[\s,.:-]*/i, '').trim();
  const lower = body.toLowerCase();

  // Stock query
  if (lower.includes('low stock') || lower.includes('check stock')) {
    const low = getLowStockItems(state.inventory);
    const reply =
      low.length === 0
        ? 'All tracked products are currently above their reorder levels.'
        : `${low.length} item${low.length === 1 ? '' : 's'} running low: ${low
            .map((i) => `${i.name} (${i.stock} left)`)
            .join(', ')}.`;
    return {
      wakeWordDetected,
      spokenText: reply,
      assistantReply: reply,
      pendingAction: null,
    };
  }

  // Favorite party
  const favMatch = body.match(
    /(?:mark|star|add|pin)\s+([a-zA-Z0-9 .'-]+?)\s+(?:as\s+)?(?:a\s+)?(?:favorite|favourite)(?:\s+(customer|retailer|supplier))?/i
  );
  if (favMatch) {
    const partyName = titleCase(favMatch[1]);
    const roleHint = (favMatch[2] || '').toLowerCase();
    const role: PartyRole =
      roleHint === 'retailer' || roleHint === 'supplier' ? 'Retailer' : 'Customer';
    const reply = `Ready to star ${partyName} as a Favorite ${role}. Tap Approve & Save to confirm.`;
    return {
      wakeWordDetected,
      spokenText: reply,
      assistantReply: reply,
      pendingAction: {
        id: actionId,
        intent: 'favorite_party',
        title: `Favorite ${role}`,
        summary: `Star ${partyName} so they stay pinned at the top of your Parties list.`,
        payload: { partyName, role },
      },
    };
  }

  // Sales Return / Purchase Return
  if (lower.includes('return') || lower.includes('refund')) {
    const amount = extractFirstNumber(body);
    const isPurchaseReturn =
      lower.includes('supplier') ||
      lower.includes('retailer') ||
      lower.includes('to ') ||
      lower.includes('damaged carton');

    const toMatch = body.match(/\bto\s+([a-zA-Z0-9 .'-]+?)(?:\s+for|\s+worth|$)/i);
    const partyFromStart = body.match(/^([a-zA-Z]+)\s+returned/i);
    const partyName = isPurchaseReturn
      ? toMatch
        ? titleCase(toMatch[1])
        : ''
      : partyFromStart
        ? titleCase(partyFromStart[1])
        : '';

    const category: LedgerCategory = isPurchaseReturn ? 'Purchase Return' : 'Sales Return';
    const reply =
      amount > 0
        ? `Prepared a ${category} of ${formatCurrency(amount)}${partyName ? ` for ${partyName}` : ''}. Please approve to save.`
        : `Prepared a ${category}${partyName ? ` for ${partyName}` : ''}. Enter the amount below and approve.`;

    return {
      wakeWordDetected,
      spokenText: reply,
      assistantReply: reply,
      pendingAction: {
        id: actionId,
        intent: isPurchaseReturn ? 'record_purchase_return' : 'record_sales_return',
        title: `Confirm ${category}`,
        summary: body || category,
        needsAmount: amount <= 0,
        payload: {
          category,
          description: body || category,
          amount,
          partyName: partyName || undefined,
          partyRole: isPurchaseReturn ? 'Retailer' : 'Customer',
        },
      },
    };
  }

  // Other income
  if (lower.includes('received') || lower.includes('commission') || lower.includes('other income')) {
    const amount = extractFirstNumber(body);
    const reply =
      amount > 0
        ? `Ready to log ${formatCurrency(amount)} under Other Income. Review and approve.`
        : 'Ready to log Other Income. Enter the amount below and approve.';
    return {
      wakeWordDetected,
      spokenText: reply,
      assistantReply: reply,
      pendingAction: {
        id: actionId,
        intent: 'record_other_income',
        title: 'Confirm Other Income',
        summary: body || 'Other income',
        needsAmount: amount <= 0,
        payload: {
          category: 'Other Income',
          description: body || 'Other income',
          amount,
        },
      },
    };
  }

  // Expense
  if (
    lower.includes('paid') ||
    lower.includes('bill') ||
    lower.includes('rent') ||
    lower.includes('salary') ||
    lower.includes('expense')
  ) {
    const amount = extractFirstNumber(body);
    const reply =
      amount > 0
        ? `Ready to log ${formatCurrency(amount)} as an Expense. Please approve before saving.`
        : 'Ready to log an Expense. Enter the amount below and approve.';
    return {
      wakeWordDetected,
      spokenText: reply,
      assistantReply: reply,
      pendingAction: {
        id: actionId,
        intent: 'record_expense',
        title: 'Confirm Expense',
        summary: body || 'Shop expense',
        needsAmount: amount <= 0,
        payload: {
          category: 'Expense',
          description: body || 'Shop expense',
          amount,
        },
      },
    };
  }

  // Purchase / Restock
  if (lower.includes('restock') || (lower.includes('from ') && !lower.includes('from us'))) {
    const matchedItem = findInventoryItem(state.inventory, lower);
    const units = extractUnits(body);
    const explicitAmtMatch = body.match(
      /(?:for|of|worth|₹|rs\.?|paid)\s*(\d+(?:,\d{3})*(?:\.\d{1,2})?)/i
    );
    let amount = 0;
    if (explicitAmtMatch) {
      amount = Number(explicitAmtMatch[1].replace(/,/g, ''));
    } else if (units <= 0) {
      amount = extractFirstNumber(body);
    }
    const fromMatch = body.match(/\bfrom\s+([a-zA-Z0-9 .'-]+?)$/i);
    const partyName = fromMatch ? titleCase(fromMatch[1]) : '';
    const itemName = matchedItem?.name || extractPurchaseItemName(body) || undefined;
    const itemLabel = itemName ? ` for ${itemName}` : '';
    const qtyLabel = units > 0 ? ` (${units} units)` : '';
    const reply =
      amount > 0
        ? `Prepared a Purchase of ${formatCurrency(amount)}${partyName ? ` from ${partyName}` : ''}${itemLabel}${qtyLabel}. Approve to save and add to stock.`
        : `Prepared a Purchase${partyName ? ` from ${partyName}` : ''}${itemLabel}${qtyLabel}. Enter the amount and approve to save and add to stock.`;
    return {
      wakeWordDetected,
      spokenText: reply,
      assistantReply: reply,
      pendingAction: {
        id: actionId,
        intent: 'record_purchase',
        title: 'Confirm Purchase',
        summary: body || 'Supplier purchase',
        needsAmount: amount <= 0,
        payload: {
          category: 'Purchase',
          description: body || 'Supplier purchase',
          amount,
          partyName: partyName || undefined,
          partyRole: 'Retailer',
          sku: matchedItem?.sku,
          itemName,
          units: units > 0 ? units : undefined,
        },
      },
    };
  }

  // Default: Sale (matches e.g. "Ram bought 3 packets of biscuits from us" or "sold tea powder for 480 to Priya")
  const matchedItem = findInventoryItem(state.inventory, lower);
  const units = extractUnits(body);

  let amount = 0;
  if (matchedItem && units > 0) {
    amount = matchedItem.unitPrice * units;
  } else {
    const explicitAmtMatch = body.match(/(?:for|of|worth|₹|rs\.?)\s*(\d+(?:,\d{3})*(?:\.\d{1,2})?)/i);
    if (explicitAmtMatch) {
      amount = Number(explicitAmtMatch[1].replace(/,/g, ''));
    } else if (!units) {
      amount = extractFirstNumber(body);
    }
  }

  const buyerStart = body.match(/^([a-zA-Z]+)\s+(?:bought|purchased|took)/i);
  const toBuyer = body.match(/\bto\s+([a-zA-Z0-9 .'-]+?)$/i);
  const partyName = buyerStart
    ? titleCase(buyerStart[1])
    : toBuyer
      ? titleCase(toBuyer[1])
      : '';

  const reply =
    amount > 0
      ? `Prepared a Sale of ${formatCurrency(amount)}${partyName ? ` for ${partyName}` : ''}${
          matchedItem && units > 0 ? ` (${units} × ${matchedItem.name})` : ''
        }. Review and approve.`
      : `Heard "${body}". Enter the amount below and approve to save it to your ledger.`;

  return {
    wakeWordDetected,
    spokenText: reply,
    assistantReply: reply,
    pendingAction: {
      id: actionId,
      intent: 'record_sale',
      title: 'Confirm Sale',
      summary:
        matchedItem && units > 0
          ? `${units} × ${matchedItem.name}${partyName ? ` — ${partyName}` : ''}`
          : body || 'Counter sale',
      needsAmount: amount <= 0,
      payload: {
        category: 'Sale',
        description:
          matchedItem && units > 0 ? `${units} × ${matchedItem.name}` : body || 'Counter sale',
        amount,
        partyName: partyName || undefined,
        partyRole: 'Customer',
        sku: matchedItem?.sku,
        units: units > 0 ? units : undefined,
      },
    },
  };
}
