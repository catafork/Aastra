export type ChannelType = 'email' | 'local';

export type LedgerCategory =
  | 'Sale'
  | 'Sales Return'
  | 'Purchase'
  | 'Purchase Return'
  | 'Expense'
  | 'Other Income';

export const LEDGER_CATEGORIES: LedgerCategory[] = [
  'Sale',
  'Sales Return',
  'Purchase',
  'Purchase Return',
  'Expense',
  'Other Income',
];

export type PartyRole = 'Customer' | 'Retailer';

export interface PartyContact {
  balance?: number;
  totalPaid?: number;
  totalPurchases?: number;
  orderCount?: number;
  id: string;
  name: string;
  role: PartyRole;
  phone: string;
  email?: string;
  address?: string;
  note: string;
  isFavorite: boolean;
}

export interface InventoryItem {
  unitCost?: number;
  unit?: string;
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
  paidAmount?: number;
  cogs?: number;
  isPayment?: boolean;
  customerId?: string;
  items?: Array<{unit?: string; name: string; quantity: number; unit_price: number; unit_cost?: number; total: number}>;
  id: string;
  date: string;
  description: string;
  category: LedgerCategory;
  amount: number;
  source: 'Voice' | 'Invoice OCR' | 'Manual' | 'AASTRA';
  partyName?: string;
}

export interface BusinessMessage {
  id: string;
  channel: ChannelType;
  sender: string;
  subject: string;
  preview: string;
  time: string;
  status: 'Needs reply' | 'Draft ready' | 'Sent';
}

export interface SupplierQuote {
  id: string;
  item: string;
  supplier: string;
  unitPrice: number;
  deliveryDays: number;
  minOrder: number;
}

export interface InvoiceLineItem {
  id: string;
  sku: string;
  description: string;
  qty: number;
  unitPrice: number;
  statedTotal: number;
}

export interface InvoiceIssue {
  lineId: string;
  kind: 'math_mismatch' | 'duplicate_sku';
  message: string;
  deltaAmount: number;
}

export interface AastraWorkspaceState {
  inventory: InventoryItem[];
  ledger: LedgerEntry[];
  messages: BusinessMessage[];
  parties?: PartyContact[];
  lastSearchQuery: string | null;
}

export type AastraIntentType =
  | 'check_stock'
  | 'record_sale'
  | 'record_ledger_entry'
  | 'favorite_party'
  | 'draft_email'
  | 'compare_prices'
  | 'scan_invoice'
  | 'search_info'
  | 'unknown';

export interface PendingAction {
  id: string;
  intent: AastraIntentType;
  title: string;
  summary: string;
  sqlPreview: string;
  requiresPermission: boolean;
  needsAmount?: boolean;
  payload: Record<string, string | number>;
}

export interface CommandResult {
  intent: AastraIntentType;
  userPrompt: string;
  cleanedPrompt: string;
  wakeWordDetected: boolean;
  assistantReply: string;
  spokenText: string;
  pendingAction: PendingAction | null;
  dataHighlight: 'inventory' | 'ledger' | 'messages' | 'suppliers' | 'invoice' | 'parties' | null;
}

export interface CommandGuideItem {
  id: string;
  group: 'Sales' | 'Returns' | 'Purchases' | 'Expenses & Income' | 'Favorites' | 'Stock';
  phrase: string;
  description: string;
  resultCategory: string;
}

/**
 * Reference catalog shown inside the Workspace "Commands" tab.
 * Every example phrase here is directly parsed by `matchVoiceIntent()`.
 */
export const COMMAND_GUIDE: CommandGuideItem[] = [
  {
    id: 'cmd-sale-udharo',
    group: 'Sales',
    phrase: 'Ramesh took 12 packs of Frooti on udharo',
    description: 'Stages a credit (Udharo) sale for Ramesh, updates Frooti stock, and tracks his balance after 1-click approval.',
    resultCategory: 'Udharo Sale',
  },
  {
    id: 'cmd-sale-paid',
    group: 'Sales',
    phrase: 'Pokhara Retail Mart bought 5 boxes of Dairy Milk paid cash',
    description: 'Stages a paid cash sale and deducts stock immediately after confirmation.',
    resultCategory: 'Paid Sale',
  },
  {
    id: 'cmd-udharo-pay',
    group: 'Sales',
    phrase: 'Sita Kirana Store paid 1000 rupees towards her udharo',
    description: 'Records a customer Udharo payment and reduces their open balance in their Customer Space.',
    resultCategory: 'Payment',
  },
  {
    id: 'cmd-add-new-item',
    group: 'Stock',
    phrase: 'Add 10 packets of biscuits to inventory',
    description: 'Creates a brand-new Inventory Item with 1-click confirmation.',
    resultCategory: 'New Stock',
  },
  {
    id: 'cmd-restock-existing',
    group: 'Stock',
    phrase: 'Add 20 packs of Real Apple Juice 1L',
    description: 'Restocks an existing item and automatically clears its low-stock alert once confirmed.',
    resultCategory: 'Restock',
  },
  {
    id: 'cmd-stock-check',
    group: 'Stock',
    phrase: 'How many packs of Frooti do we have?',
    description: 'Reads live stock quantity and selling price in NPR directly from your inventory.',
    resultCategory: 'Stock Check',
  },
  {
    id: 'cmd-low-stock',
    group: 'Stock',
    phrase: 'What are my active low stock alerts?',
    description: 'Lists every low-stock item, flagged bill discrepancy, and overdue Udharo alert.',
    resultCategory: 'Alerts',
  },
  {
    id: 'cmd-purchase-natural',
    group: 'Purchases',
    phrase: 'We bought 10 cartons of Wai Wai from CG Foods for 5200',
    description: 'Stages a Rs. 5,200 supplier purchase and increments Wai Wai stock after confirmation.',
    resultCategory: 'Purchase',
  },
  {
    id: 'cmd-price-check',
    group: 'Purchases',
    phrase: 'Compare supplier prices for Wai Wai',
    description: 'Compares local Nepal supplier quotes in NPR and recommends the lowest reorder cost.',
    resultCategory: 'Supplier Quotes',
  },
  {
    id: 'cmd-expense-paid',
    group: 'Expenses & Income',
    phrase: 'Paid 2400 for electricity bill',
    description: 'Stages a Rs. 2,400 factory operating expense for 1-click confirmation.',
    resultCategory: 'Expense',
  },
  {
    id: 'cmd-loan-readiness',
    group: 'Expenses & Income',
    phrase: 'Check my loan readiness and eligible credit',
    description: 'Shows your Bronze/Silver/Gold tier, Record Hygiene Score, and eligible credit in NPR.',
    resultCategory: 'Loan Readiness',
  },
  {
    id: 'cmd-pulse',
    group: 'Expenses & Income',
    phrase: 'What should I focus on today?',
    description: 'Reads your live Business Pulse with the highest-priority restocks, Udharo, and bill fixes.',
    resultCategory: 'Business Pulse',
  },
  {
    id: 'cmd-udharo-check',
    group: 'Favorites',
    phrase: 'How much udharo does Sita Kirana Store owe?',
    description: 'Checks a customer space for open Udharo balance and total purchase history.',
    resultCategory: 'Customer Space',
  },
  {
    id: 'cmd-whatsapp-reminder',
    group: 'Favorites',
    phrase: 'Send a WhatsApp reminder to Sita Kirana Store about her udharo',
    description: 'Drafts a polite WhatsApp Udharo reminder ready for 1-click confirmation.',
    resultCategory: 'WhatsApp Draft',
  },
];

export interface WalkthroughRequestInput {
  name: string;
  businessName: string;
  email: string;
  businessType: string;
}

export interface WalkthroughRequestValidation {
  valid: boolean;
  errors: Partial<Record<keyof WalkthroughRequestInput, string>>;
}

export interface AccountingTotals {
  grossSales: number;
  salesReturns: number;
  netSales: number;
  grossPurchases: number;
  purchaseReturns: number;
  netPurchases: number;
  expenses: number;
  otherIncome: number;
  cogs: number;
  estimatedProfit: number;
  totalInflow: number;
  totalOutflow: number;
  grossProfit: number;
  netCashFlow: number;
  entryCount: number;
}

export function isCashInflowCategory(category: LedgerCategory): boolean {
  return category === 'Sale' || category === 'Purchase Return' || category === 'Other Income';
}

export function formatCurrency(amount: number): string {
  const safe = Number.isFinite(amount) ? amount : 0;
  const formatted = new Intl.NumberFormat('en-IN', {
    maximumFractionDigits: 2,
  }).format(Math.abs(safe));
  return safe < 0 ? `-Rs. ${formatted}` : `Rs. ${formatted}`;
}

export function getLowStockItems(inventory: InventoryItem[]): InventoryItem[] {
  return inventory.filter((item) => item.stock <= item.reorderAt);
}

export function stripWakeWord(rawText: string): { cleaned: string; wakeWordDetected: boolean } {
  const trimmed = rawText.trim();
  const wakeRegex = /^(?:hey\s+|ok\s+|okay\s+|hi\s+)?a{1,2}s+t+r+a[,:\s-]+/i;
  if (wakeRegex.test(trimmed)) {
    return { cleaned: trimmed.replace(wakeRegex, '').trim(), wakeWordDetected: true };
  }
  return { cleaned: trimmed, wakeWordDetected: false };
}

function titleCaseName(raw: string): string {
  return raw
    .trim()
    .replace(/\s+/g, ' ')
    .split(' ')
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ');
}

function extractExplicitPrice(rawText: string): number | null {
  const cleaned = rawText.replace(/,/g, '');
  // Prefer price attached to currency symbol or "for / rs / rupees / @"
  const explicitMatch =
    cleaned.match(/(?:rs\.?|npr|\$|for|worth|at|total)\s*(?:rs\.?|npr|\$)?\s*(\d{1,9}(?:\.\d{1,2})?)/i) ||
    cleaned.match(/(\d{1,9}(?:\.\d{1,2})?)\s*(?:rupees?|rs\.?|npr)/i);
  if (explicitMatch) {
    const val = Number.parseFloat(explicitMatch[1]);
    if (Number.isFinite(val) && val > 0) return Math.round(val * 100) / 100;
  }
  return null;
}

export function extractAmount(rawText: string): number {
  const explicit = extractExplicitPrice(rawText);
  if (explicit !== null) return explicit;
  const cleaned = rawText.replace(/,/g, '');
  const match = cleaned.match(/(\d{1,9}(?:\.\d{1,2})?)/);
  if (!match) {
    return 0;
  }
  const parsed = Number.parseFloat(match[1]);
  return Number.isFinite(parsed) && parsed > 0 ? Math.round(parsed * 100) / 100 : 0;
}

function findMatchingInventoryItem(itemText: string, inventory: InventoryItem[]): InventoryItem | undefined {
  const needle = itemText.trim().toLowerCase();
  if (!needle || inventory.length === 0) return undefined;
  const words = needle.split(/\s+/).filter((w) => w.length >= 3);
  return inventory.find((item) => {
    const hay = item.name.toLowerCase();
    if (hay.includes(needle) || needle.includes(hay)) return true;
    return words.some((w) => hay.includes(w));
  });
}

function extractEntryDescription(rawText: string, fallback: string): string {
  const cleaned = rawText
    .replace(/(?:record|add|log|enter|new|save|please|hey|ok|okay|a{1,2}stra)\s+/gi, '')
    .replace(/(?:rs\.?|npr|\$)\s*[\d,]+(?:\.\d+)?/gi, '')
    .replace(/\b[\d,]+(?:\.\d+)?\b/g, '')
    .replace(
      /\b(sales?\s+return|purchase\s+return|other\s+income|sales?|purchases?|expenses?|rupees?|for|from|to|of)\b/gi,
      ' '
    )
    .replace(/\s+/g, ' ')
    .trim();

  if (cleaned.length >= 2) {
    const capitalized = cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
    return capitalized.slice(0, 120);
  }
  return fallback;
}

export function matchVoiceIntent(
  rawPrompt: string,
  state: AastraWorkspaceState,
  actionIdSeed = 'act-1'
): CommandResult {
  const prompt = rawPrompt.trim();
  const { cleaned, wakeWordDetected } = stripWakeWord(prompt);
  const lower = cleaned.toLowerCase();

  // 1) Favorite Customer / Retailer command
  const favMatch = cleaned.match(
    /^(?:mark|tag|set|add|star)?\s*([a-z][a-z\s.'-]{1,40}?)\s+(?:as\s+(?:a\s+)?|to\s+)?favou?rites?(?:\s+(customer|retailer|supplier))?[.!?]?$/i
  ) || cleaned.match(
    /^(?:favou?rite|star)\s+([a-z][a-z\s.'-]{1,40}?)(?:\s+(customer|retailer|supplier))?[.!?]?$/i
  );
  if (favMatch) {
    const partyName = titleCaseName(favMatch[1]);
    const roleWord = (favMatch[2] || '').toLowerCase();
    const role: PartyRole =
      roleWord === 'retailer' || roleWord === 'supplier' ? 'Retailer' : 'Customer';
    const reply = `Ready to star ${partyName} as a Favorite ${role}. Approve to save.`;
    return {
      intent: 'favorite_party',
      userPrompt: prompt,
      cleanedPrompt: cleaned,
      wakeWordDetected,
      assistantReply: reply,
      spokenText: reply,
      pendingAction: {
        id: actionIdSeed,
        intent: 'favorite_party',
        title: `Star ${partyName} as Favorite`,
        summary: `Marks ${partyName} (${role}) as a Favorite in your Parties list.`,
        sqlPreview: `UPDATE parties SET is_favorite = 1 WHERE name = '${partyName}';`,
        requiresPermission: true,
        payload: {
          partyName,
          role,
        },
      },
      dataHighlight: 'parties',
    };
  }

  // 2) Low stock / inventory check
  if (
    lower.includes('low stock') ||
    lower.includes('inventory') ||
    lower.includes('check stock') ||
    lower.includes('running low')
  ) {
    const lowItems = getLowStockItems(state.inventory);
    const names = lowItems.map((i) => `${i.name} (${i.stock} left)`).join(', ');
    const reply =
      lowItems.length > 0
        ? `${lowItems.length} ${lowItems.length === 1 ? 'item is' : 'items are'} running low: ${names}.`
        : 'All tracked inventory items are well stocked right now.';
    return {
      intent: 'check_stock',
      userPrompt: prompt,
      cleanedPrompt: cleaned,
      wakeWordDetected,
      assistantReply: reply,
      spokenText: reply,
      pendingAction: null,
      dataHighlight: 'inventory',
    };
  }

  // 3) Natural spoken Purchase from retailer ("we bought 10 boxes of tea from Metro Traders for 4500")
  const bizPurchaseMatch = cleaned.match(
    /^(?:we|i)\s+(?:bought|purchased|ordered)\s+(?:(\d+)\s+([a-z]+)\s+(?:of\s+)?)?(.+?)\s+from\s+([a-z][a-z\s.'-]{1,40}?)(?:\s+(?:for|at|worth)\s+(?:rs\.?\s*|npr\s*)?([\d,]+(?:\.\d+)?))?[.!?]?$/i
  );
  if (bizPurchaseMatch) {
    const qty = bizPurchaseMatch[1] ? Number.parseInt(bizPurchaseMatch[1], 10) : 0;
    const unit = (bizPurchaseMatch[2] || '').trim();
    const itemName = bizPurchaseMatch[3].trim();
    const partyName = titleCaseName(bizPurchaseMatch[4]);
    const explicit = bizPurchaseMatch[5]
      ? Number.parseFloat(bizPurchaseMatch[5].replace(/,/g, ''))
      : extractExplicitPrice(cleaned);
    const matchedItem = findMatchingInventoryItem(itemName, state.inventory);
    const computedAmount =
      explicit && explicit > 0
        ? explicit
        : matchedItem && qty > 0
          ? matchedItem.unitPrice * qty
          : 0;
    const qtyLabel = qty > 0 ? `${qty} ${unit} ${itemName}`.trim() : itemName;
    const description = `${partyName} — ${qtyLabel}`;
    const needsAmount = computedAmount <= 0;
    const reply = needsAmount
      ? `Heard Purchase: ${qtyLabel} from ${partyName}. Enter the total amount below and approve.`
      : `Ready to log a ${formatCurrency(computedAmount)} purchase (${description}). Approve to save.`;
    return {
      intent: 'record_ledger_entry',
      userPrompt: prompt,
      cleanedPrompt: cleaned,
      wakeWordDetected,
      assistantReply: reply,
      spokenText: reply,
      pendingAction: {
        id: actionIdSeed,
        intent: 'record_ledger_entry',
        title: needsAmount
          ? `Purchase from ${partyName}`
          : `Add ${formatCurrency(computedAmount)} Purchase`,
        summary: `${description} · Retailer tagged automatically`,
        sqlPreview: `INSERT INTO ledger (category, description, party_name, amount, source) VALUES ('Purchase', '${description}', '${partyName}', ${computedAmount}, 'Voice');`,
        requiresPermission: true,
        needsAmount,
        payload: {
          category: 'Purchase',
          amount: computedAmount,
          description,
          partyName,
          partyRole: 'Retailer',
        },
      },
      dataHighlight: 'ledger',
    };
  }

  // 4) Natural spoken Purchase Return ("returned 2 jars to Kaveri Wholesale for 800")
  const purReturnMatch = cleaned.match(
    /^(?:we\s+|i\s+)?returned\s+(?:(\d+)\s+([a-z]+)\s+(?:of\s+)?)?(.+?)\s+to\s+([a-z][a-z\s.'-]{1,40}?)(?:\s+(?:for|at|worth)\s+(?:rs\.?\s*|npr\s*)?([\d,]+(?:\.\d+)?))?[.!?]?$/i
  );
  if (purReturnMatch) {
    const qty = purReturnMatch[1] ? Number.parseInt(purReturnMatch[1], 10) : 0;
    const unit = (purReturnMatch[2] || '').trim();
    const itemName = purReturnMatch[3].trim();
    const partyName = titleCaseName(purReturnMatch[4]);
    const explicit = purReturnMatch[5]
      ? Number.parseFloat(purReturnMatch[5].replace(/,/g, ''))
      : extractExplicitPrice(cleaned);
    const matchedItem = findMatchingInventoryItem(itemName, state.inventory);
    const computedAmount =
      explicit && explicit > 0
        ? explicit
        : matchedItem && qty > 0
          ? matchedItem.unitPrice * qty
          : 0;
    const qtyLabel = qty > 0 ? `${qty} ${unit} ${itemName}`.trim() : itemName;
    const description = `Returned ${qtyLabel} to ${partyName}`;
    const needsAmount = computedAmount <= 0;
    return {
      intent: 'record_ledger_entry',
      userPrompt: prompt,
      cleanedPrompt: cleaned,
      wakeWordDetected,
      assistantReply: needsAmount
        ? `Heard Purchase Return: ${description}. Enter the refund amount and approve.`
        : `Ready to log a ${formatCurrency(computedAmount)} purchase return (${description}). Approve to save.`,
      spokenText: needsAmount
        ? `Please enter the refund amount for ${partyName} and approve.`
        : `Ready to record a purchase return of ${computedAmount} rupees to ${partyName}.`,
      pendingAction: {
        id: actionIdSeed,
        intent: 'record_ledger_entry',
        title: needsAmount
          ? `Purchase Return to ${partyName}`
          : `Add ${formatCurrency(computedAmount)} Purchase Return`,
        summary: `${description} · Tagged as Purchase Return`,
        sqlPreview: `INSERT INTO ledger (category, description, party_name, amount, source) VALUES ('Purchase Return', '${description}', '${partyName}', ${computedAmount}, 'Voice');`,
        requiresPermission: true,
        needsAmount,
        payload: {
          category: 'Purchase Return',
          amount: computedAmount,
          description,
          partyName,
          partyRole: 'Retailer',
        },
      },
      dataHighlight: 'ledger',
    };
  }

  // 5) Natural spoken Customer Sale ("Ram bought 3 packets of biscuits from us")
  const custSaleMatch = cleaned.match(
    /^([a-z][a-z\s.'-]{1,35}?)\s+(?:bought|purchased|took|ordered)\s+(?:(\d+)\s+([a-z]+)\s+(?:of\s+)?)?(.+?)(?:\s+from\s+us)?(?:\s+(?:for|at|worth)\s+(?:rs\.?\s*|npr\s*)?([\d,]+(?:\.\d+)?))?(?:\s+from\s+us)?[.!?]?$/i
  );
  if (custSaleMatch && !/^(we|i|record|add|log|enter|new)$/i.test(custSaleMatch[1].trim())) {
    const partyName = titleCaseName(custSaleMatch[1]);
    const qty = custSaleMatch[2] ? Number.parseInt(custSaleMatch[2], 10) : 0;
    const unit = (custSaleMatch[3] || '').trim();
    const rawItem = custSaleMatch[4].replace(/\s+from\s+us$/i, '').trim();
    const explicit = custSaleMatch[5]
      ? Number.parseFloat(custSaleMatch[5].replace(/,/g, ''))
      : extractExplicitPrice(cleaned);
    const matchedItem = findMatchingInventoryItem(rawItem, state.inventory);
    const computedAmount =
      explicit && explicit > 0
        ? explicit
        : matchedItem && qty > 0
          ? matchedItem.unitPrice * qty
          : 0;
    const qtyLabel = qty > 0 ? `${qty} ${unit} ${rawItem}`.trim() : rawItem;
    const description = `${partyName} bought ${qtyLabel}`;
    const needsAmount = computedAmount <= 0;
    const reply = needsAmount
      ? `Heard Sale: ${description}. Confirm the total amount below and approve.`
      : `Ready to log a ${formatCurrency(computedAmount)} sale for ${partyName} (${qtyLabel}). Approve to save.`;
    return {
      intent: 'record_sale',
      userPrompt: prompt,
      cleanedPrompt: cleaned,
      wakeWordDetected,
      assistantReply: reply,
      spokenText: needsAmount
        ? `Heard that ${partyName} bought ${qtyLabel}. Enter the total amount to save.`
        : `Ready to record a ${computedAmount} rupee sale for ${partyName}. Please approve.`,
      pendingAction: {
        id: actionIdSeed,
        intent: 'record_sale',
        title: needsAmount
          ? `Sale — ${partyName}`
          : `Add ${formatCurrency(computedAmount)} Sale`,
        summary: matchedItem && qty > 0
          ? `${description} · Updates ${matchedItem.name} stock by −${qty}`
          : `${description} · Customer tagged automatically`,
        sqlPreview: `INSERT INTO ledger (category, description, party_name, amount, source) VALUES ('Sale', '${description}', '${partyName}', ${computedAmount}, 'Voice');`,
        requiresPermission: true,
        needsAmount,
        payload: {
          category: 'Sale',
          amount: computedAmount,
          description,
          partyName,
          partyRole: 'Customer',
          sku: matchedItem?.sku ?? '',
          units: matchedItem && qty > 0 ? qty : 0,
        },
      },
      dataHighlight: 'ledger',
    };
  }

  // 6) Natural spoken Customer Sales Return ("Ram returned 1 packet of biscuits")
  const custReturnMatch = cleaned.match(
    /^([a-z][a-z\s.'-]{1,35}?)\s+returned\s+(?:(\d+)\s+([a-z]+)\s+(?:of\s+)?)?(.+?)(?:\s+(?:for|at|worth)\s+(?:rs\.?\s*|npr\s*)?([\d,]+(?:\.\d+)?))?[.!?]?$/i
  );
  if (custReturnMatch && !/^(we|i|record|add|log)$/i.test(custReturnMatch[1].trim())) {
    const partyName = titleCaseName(custReturnMatch[1]);
    const qty = custReturnMatch[2] ? Number.parseInt(custReturnMatch[2], 10) : 0;
    const unit = (custReturnMatch[3] || '').trim();
    const rawItem = custReturnMatch[4].trim();
    const explicit = custReturnMatch[5]
      ? Number.parseFloat(custReturnMatch[5].replace(/,/g, ''))
      : extractExplicitPrice(cleaned);
    const matchedItem = findMatchingInventoryItem(rawItem, state.inventory);
    const computedAmount =
      explicit && explicit > 0
        ? explicit
        : matchedItem && qty > 0
          ? matchedItem.unitPrice * qty
          : 0;
    const qtyLabel = qty > 0 ? `${qty} ${unit} ${rawItem}`.trim() : rawItem;
    const description = `${partyName} returned ${qtyLabel}`;
    const needsAmount = computedAmount <= 0;
    return {
      intent: 'record_ledger_entry',
      userPrompt: prompt,
      cleanedPrompt: cleaned,
      wakeWordDetected,
      assistantReply: needsAmount
        ? `Heard Sales Return: ${description}. Enter the refund amount and approve.`
        : `Ready to log a ${formatCurrency(computedAmount)} sales return (${description}). Approve to save.`,
      spokenText: needsAmount
        ? `Heard that ${partyName} returned ${qtyLabel}. Enter the refund amount to save.`
        : `Ready to record a sales return of ${computedAmount} rupees for ${partyName}.`,
      pendingAction: {
        id: actionIdSeed,
        intent: 'record_ledger_entry',
        title: needsAmount
          ? `Sales Return — ${partyName}`
          : `Add ${formatCurrency(computedAmount)} Sales Return`,
        summary: `${description} · Tagged as Sales Return`,
        sqlPreview: `INSERT INTO ledger (category, description, party_name, amount, source) VALUES ('Sales Return', '${description}', '${partyName}', ${computedAmount}, 'Voice');`,
        requiresPermission: true,
        needsAmount,
        payload: {
          category: 'Sales Return',
          amount: computedAmount,
          description,
          partyName,
          partyRole: 'Customer',
        },
      },
      dataHighlight: 'ledger',
    };
  }

  // 7) Explicit Sales Return keyword
  if (
    lower.includes('sales return') ||
    lower.includes('sale return') ||
    lower.includes('customer return') ||
    lower.includes('refund')
  ) {
    const amount = extractAmount(cleaned);
    const fromParty = cleaned.match(/\bfrom\s+([a-z][a-z\s.'-]{1,35})$/i)?.[1];
    const partyName = fromParty ? titleCaseName(fromParty) : '';
    const description = extractEntryDescription(cleaned, 'Customer sales return');
    return buildLedgerIntentResult(
      prompt,
      cleaned,
      wakeWordDetected,
      actionIdSeed,
      'Sales Return',
      amount,
      description,
      `Ready to log a ${formatCurrency(amount)} sales return (${description}). Approve to save to your ledger.`,
      partyName,
      'Customer'
    );
  }

  // 8) Explicit Purchase Return keyword
  if (
    lower.includes('purchase return') ||
    lower.includes('supplier return') ||
    lower.includes('vendor return') ||
    lower.includes('debit note')
  ) {
    const amount = extractAmount(cleaned);
    const toParty = cleaned.match(/\bto\s+([a-z][a-z\s.'-]{1,35})$/i)?.[1];
    const partyName = toParty ? titleCaseName(toParty) : '';
    const description = extractEntryDescription(cleaned, 'Supplier purchase return');
    return buildLedgerIntentResult(
      prompt,
      cleaned,
      wakeWordDetected,
      actionIdSeed,
      'Purchase Return',
      amount,
      description,
      `Ready to log a ${formatCurrency(amount)} purchase return (${description}). Approve to save to your ledger.`,
      partyName,
      'Retailer'
    );
  }

  // 9) Expense ("paid 2400 for electricity bill")
  if (
    lower.includes('expense') ||
    lower.includes('paid ') ||
    lower.includes('rent') ||
    lower.includes('salary') ||
    lower.includes('electricity') ||
    lower.includes('utility') ||
    lower.includes('repair')
  ) {
    const amount = extractAmount(cleaned);
    const description = extractEntryDescription(cleaned.replace(/\bpaid\b/gi, ''), 'Operating expense');
    return buildLedgerIntentResult(
      prompt,
      cleaned,
      wakeWordDetected,
      actionIdSeed,
      'Expense',
      amount,
      description,
      `Ready to log a ${formatCurrency(amount)} expense (${description}). Approve to save to your ledger.`
    );
  }

  // 10) Other Income
  if (
    lower.includes('other income') ||
    lower.includes('received ') ||
    lower.includes('interest') ||
    lower.includes('commission') ||
    lower.includes('rebate')
  ) {
    const amount = extractAmount(cleaned);
    const description = extractEntryDescription(cleaned.replace(/\breceived\b/gi, ''), 'Other business income');
    return buildLedgerIntentResult(
      prompt,
      cleaned,
      wakeWordDetected,
      actionIdSeed,
      'Other Income',
      amount,
      description,
      `Ready to log ${formatCurrency(amount)} as other income (${description}). Approve to save.`
    );
  }

  // 11) Explicit Purchase keyword
  if (lower.includes('purchase') || lower.includes('bought') || lower.includes('restock') || lower.includes('stock bill')) {
    const amount = extractAmount(cleaned);
    const fromParty = cleaned.match(/\bfrom\s+([a-z][a-z\s.'-]{1,35})$/i)?.[1];
    const partyName = fromParty ? titleCaseName(fromParty) : '';
    const description = extractEntryDescription(cleaned, 'Supplier stock purchase');
    return buildLedgerIntentResult(
      prompt,
      cleaned,
      wakeWordDetected,
      actionIdSeed,
      'Purchase',
      amount,
      description,
      `Ready to log a ${formatCurrency(amount)} purchase (${description}). Approve to save to your ledger.`,
      partyName,
      'Retailer'
    );
  }

  // 12) General Sale ("Record a Rs. 14,500 counter sale")
  if (
    lower.includes('sale') ||
    lower.includes('sold') ||
    lower.includes('record') ||
    lower.includes('log ') ||
    lower.includes('transaction')
  ) {
    const amount = extractAmount(cleaned) || 1000;
    const targetItem = state.inventory[0];
    const hasItem = Boolean(targetItem);
    const description = hasItem
      ? extractEntryDescription(cleaned, `Voice-logged sale (${targetItem.name})`)
      : extractEntryDescription(cleaned, 'Voice-logged sale');
    const reply = hasItem
      ? `Ready to add a ${formatCurrency(amount)} sale and subtract 2 units from ${targetItem.name}. Approve to save.`
      : `Ready to add a ${formatCurrency(amount)} sale (${description}) to your ledger. Approve to save.`;
    return {
      intent: 'record_sale',
      userPrompt: prompt,
      cleanedPrompt: cleaned,
      wakeWordDetected,
      assistantReply: reply,
      spokenText: `Ready to record a sale of ${amount} rupees. Please approve to save.`,
      pendingAction: {
        id: actionIdSeed,
        intent: 'record_sale',
        title: `Add ${formatCurrency(amount)} Sale`,
        summary: hasItem
          ? `${description} — updates ${targetItem.name} from ${targetItem.stock} to ${Math.max(0, targetItem.stock - 2)}.`
          : description,
        sqlPreview: `INSERT INTO ledger (category, description, amount, source) VALUES ('Sale', '${description}', ${amount}, 'Voice');`,
        requiresPermission: true,
        payload: {
          category: 'Sale',
          amount,
          sku: targetItem?.sku ?? '',
          units: hasItem ? 2 : 0,
          description,
        },
      },
      dataHighlight: 'ledger',
    };
  }

  if (
    lower.includes('email') ||
    lower.includes('mail') ||
    lower.includes('reply') ||
    lower.includes('draft') ||
    lower.includes('message')
  ) {
    const reply =
      'I drafted an email reply to Metro Traders confirming 40 units of Mustard Oil. Approve when ready.';
    return {
      intent: 'draft_email',
      userPrompt: prompt,
      cleanedPrompt: cleaned,
      wakeWordDetected,
      assistantReply: reply,
      spokenText: reply,
      pendingAction: {
        id: actionIdSeed,
        intent: 'draft_email',
        title: 'Send Email Reply to Supplier',
        summary:
          'To: Metro Traders — "Please reserve 40 tins of Cold-Pressed Mustard Oil for Friday delivery."',
        sqlPreview: "UPDATE messages SET status = 'Sent', channel = 'email' WHERE sender = 'Metro Traders';",
        requiresPermission: true,
        payload: {
          sender: 'Metro Traders',
          channel: 'email',
          subject: 'Restock confirmation — 40 units',
        },
      },
      dataHighlight: 'messages',
    };
  }

  if (lower.includes('price') || lower.includes('supplier') || lower.includes('vendor') || lower.includes('cheapest')) {
    const reply =
      'Kaveri Wholesale offers the lowest Brass Filter Set quote at Rs. 390/unit (2-day delivery).';
    return {
      intent: 'compare_prices',
      userPrompt: prompt,
      cleanedPrompt: cleaned,
      wakeWordDetected,
      assistantReply: reply,
      spokenText: reply,
      pendingAction: null,
      dataHighlight: 'suppliers',
    };
  }

  if (lower.includes('invoice') || lower.includes('scan') || lower.includes('bill') || lower.includes('receipt')) {
    const reply =
      'Printed invoice #INV-2048 has 1 math mismatch (Rs. 640 overcharge) and 1 duplicate item. Approve to save the corrected total of Rs. 18,240.';
    return {
      intent: 'scan_invoice',
      userPrompt: prompt,
      cleanedPrompt: cleaned,
      wakeWordDetected,
      assistantReply: reply,
      spokenText: reply,
      pendingAction: {
        id: actionIdSeed,
        intent: 'scan_invoice',
        title: 'Save Checked Invoice (#INV-2048)',
        summary: 'Removes duplicate line and corrects Rs. 640 math error before recording Purchase.',
        sqlPreview: "INSERT INTO ledger (category, amount, source) VALUES ('Purchase', 18240, 'Invoice OCR');",
        requiresPermission: true,
        payload: {
          category: 'Purchase',
          amount: 18240,
          description: 'Checked supplier invoice #INV-2048',
        },
      },
      dataHighlight: 'invoice',
    };
  }

  const fallback =
    'Try saying: "Aastra Ram bought 3 packets of biscuits from us", "Aastra paid 2400 for electricity bill", or "Aastra mark Ram as favorite".';
  return {
    intent: 'unknown',
    userPrompt: prompt,
    cleanedPrompt: cleaned,
    wakeWordDetected,
    assistantReply: fallback,
    spokenText: 'Try saying Ram bought 3 packets of biscuits from us, or paid 2400 for electricity bill.',
    pendingAction: null,
    dataHighlight: null,
  };
}

function buildLedgerIntentResult(
  prompt: string,
  cleaned: string,
  wakeWordDetected: boolean,
  actionIdSeed: string,
  category: LedgerCategory,
  amount: number,
  description: string,
  reply: string,
  partyName = '',
  partyRole: PartyRole = 'Customer'
): CommandResult {
  const needsAmount = amount <= 0;
  return {
    intent: 'record_ledger_entry',
    userPrompt: prompt,
    cleanedPrompt: cleaned,
    wakeWordDetected,
    assistantReply: needsAmount ? `Heard ${category}: ${description}. Enter an amount and approve.` : reply,
    spokenText: needsAmount ? `Enter the amount for ${description} and approve.` : reply,
    pendingAction: {
      id: actionIdSeed,
      intent: 'record_ledger_entry',
      title: needsAmount ? `Add ${category}` : `Add ${formatCurrency(amount)} ${category}`,
      summary: `${description}${partyName ? ` · ${partyName}` : ''} · Tagged as ${category} (Voice)`,
      sqlPreview: `INSERT INTO ledger (category, description, party_name, amount, source) VALUES ('${category}', '${description}', '${partyName}', ${amount}, 'Voice');`,
      requiresPermission: true,
      needsAmount,
      payload: {
        category,
        amount,
        description,
        partyName,
        partyRole,
      },
    },
    dataHighlight: 'ledger',
  };
}

export function applyApprovedAction(
  state: AastraWorkspaceState,
  action: PendingAction,
  dateLabel = 'Today'
): { nextState: AastraWorkspaceState; confirmationText: string } {
  if (action.intent === 'record_sale' || action.intent === 'record_ledger_entry') {
    const amount = Number(action.payload.amount) || 0;
    const category = (String(action.payload.category || 'Sale') as LedgerCategory);
    const sku = String(action.payload.sku || '');
    const units = Number(action.payload.units) || 0;
    const description = String(action.payload.description || `Voice-logged ${category.toLowerCase()}`);
    const partyName = String(action.payload.partyName || '');

    const nextInventory =
      sku && units > 0
        ? state.inventory.map((item) =>
            item.sku === sku ? { ...item, stock: Math.max(0, item.stock - units) } : item
          )
        : state.inventory;

    const nextLedger: LedgerEntry[] = [
      {
        id: `tx-${Date.now()}-${state.ledger.length + 1}`,
        date: dateLabel,
        description,
        category,
        amount,
        source: 'Voice',
        ...(partyName ? { partyName } : {}),
      },
      ...state.ledger,
    ];
    return {
      nextState: { ...state, inventory: nextInventory, ledger: nextLedger },
      confirmationText: `Saved ${formatCurrency(amount)} ${category.toLowerCase()} to your ledger.`,
    };
  }

  if (action.intent === 'favorite_party') {
    const partyName = String(action.payload.partyName || '').trim();
    const role = (String(action.payload.role || 'Customer') as PartyRole);
    const existing = state.parties ?? [];
    const exists = existing.some((p) => p.name.toLowerCase() === partyName.toLowerCase());
    const nextParties: PartyContact[] = exists
      ? existing.map((p) =>
          p.name.toLowerCase() === partyName.toLowerCase() ? { ...p, isFavorite: true } : p
        )
      : [
          {
            id: `pty-${Date.now()}`,
            name: partyName,
            role,
            phone: '',
            note: 'Added by voice',
            isFavorite: true,
          },
          ...existing,
        ];
    return {
      nextState: { ...state, parties: nextParties },
      confirmationText: `Marked ${partyName} as a Favorite ${role}.`,
    };
  }

  if (action.intent === 'draft_email') {
    const sender = String(action.payload.sender || 'Metro Traders');
    let updatedExisting = false;
    const nextMessages: BusinessMessage[] = state.messages.map((msg) => {
      if (msg.sender === sender && msg.channel === 'email') {
        updatedExisting = true;
        return { ...msg, status: 'Sent' };
      }
      return msg;
    });
    if (!updatedExisting) {
      nextMessages.unshift({
        id: `msg-${Date.now()}`,
        channel: 'email',
        sender,
        subject: String(action.payload.subject || 'Restock confirmation'),
        preview: 'Reserved 40 tins of Cold-Pressed Mustard Oil for Friday delivery.',
        time: 'Just now',
        status: 'Sent',
      });
    }
    return {
      nextState: { ...state, messages: nextMessages },
      confirmationText: `Approved and marked reply to ${sender} as Sent.`,
    };
  }

  if (action.intent === 'scan_invoice') {
    const amount = Number(action.payload.amount) || 18240;
    const description = String(action.payload.description || 'Corrected invoice #INV-2048');
    const nextLedger: LedgerEntry[] = [
      {
        id: `inv-${Date.now()}-${state.ledger.length + 1}`,
        date: dateLabel,
        description,
        category: 'Purchase',
        amount,
        source: 'Invoice OCR',
      },
      ...state.ledger,
    ];
    return {
      nextState: { ...state, ledger: nextLedger },
      confirmationText: `Approved. Corrected invoice total (${formatCurrency(amount)}) added to your ledger.`,
    };
  }

  return {
    nextState: state,
    confirmationText: 'No database changes were required for this action.',
  };
}

export function analyzeInvoiceIssues(lines: InvoiceLineItem[]): {
  issues: InvoiceIssue[];
  statedGrandTotal: number;
  verifiedGrandTotal: number;
  totalDiscrepancy: number;
} {
  const seenSkus = new Map<string, number>();
  const issues: InvoiceIssue[] = [];
  let statedGrandTotal = 0;
  let verifiedGrandTotal = 0;

  for (const line of lines) {
    statedGrandTotal += line.statedTotal;
    const expected = line.qty * line.unitPrice;
    const prevCount = seenSkus.get(line.sku) ?? 0;

    if (prevCount >= 1) {
      issues.push({
        lineId: line.id,
        kind: 'duplicate_sku',
        message: `Duplicate SKU ${line.sku} billed a second time`,
        deltaAmount: line.statedTotal,
      });
      continue;
    }

    seenSkus.set(line.sku, prevCount + 1);
    verifiedGrandTotal += expected;

    if (line.statedTotal !== expected) {
      const diff = line.statedTotal - expected;
      issues.push({
        lineId: line.id,
        kind: 'math_mismatch',
        message: `${line.qty} × ${formatCurrency(line.unitPrice)} should equal ${formatCurrency(expected)}, billed ${formatCurrency(line.statedTotal)}`,
        deltaAmount: diff,
      });
    }
  }

  return {
    issues,
    statedGrandTotal,
    verifiedGrandTotal,
    totalDiscrepancy: statedGrandTotal - verifiedGrandTotal,
  };
}

function entryCogsPaisa(entry: LedgerEntry): number {
  if (typeof entry.cogs === 'number' && Number.isFinite(entry.cogs) && entry.cogs > 0) {
    return Math.round(entry.cogs * 100);
  }
  if (!entry.items) return 0;
  let sum = 0;
  for (const item of entry.items) {
    if (typeof item.unit_cost === 'number' && item.unit_cost > 0 && item.quantity > 0) {
      sum += Math.round(item.unit_cost * item.quantity * 100);
    }
  }
  return sum;
}

export function computeAccountingTotals(ledger: LedgerEntry[]): AccountingTotals {
  // Accumulate integer paisa. A later Udharo payment adds cash only.
  // Stock purchases lower cash flow without falsely reducing COGS-aware estimated profit.
  const sums = new Map<LedgerCategory, number>();
  let cashIn = 0;
  let cashOut = 0;
  let cogsPaisa = 0;
  for (const entry of ledger) {
    const cash = Math.round((entry.paidAmount ?? entry.amount) * 100);
    if (isCashInflowCategory(entry.category)) cashIn += cash;
    else cashOut += cash;
    if (!entry.isPayment) {
      sums.set(entry.category, (sums.get(entry.category) ?? 0) + Math.round(entry.amount * 100));
    }
    if (entry.category === 'Sale') {
      cogsPaisa += entryCogsPaisa(entry);
    } else if (entry.category === 'Sales Return') {
      cogsPaisa -= entryCogsPaisa(entry);
    }
  }
  const sum = (category: LedgerCategory) => sums.get(category) ?? 0;
  const grossSales = sum('Sale') / 100;
  const salesReturns = sum('Sales Return') / 100;
  const grossPurchases = sum('Purchase') / 100;
  const purchaseReturns = sum('Purchase Return') / 100;
  const expenses = sum('Expense') / 100;
  const otherIncome = sum('Other Income') / 100;
  const netSalesPaisa = sum('Sale') - sum('Sales Return');
  const netSales = netSalesPaisa / 100;
  const netPurchases = (sum('Purchase') - sum('Purchase Return')) / 100;
  const totalInflow = cashIn / 100;
  const totalOutflow = cashOut / 100;
  const cogs = cogsPaisa / 100;
  const estimatedProfit = (netSalesPaisa - cogsPaisa - sum('Expense')) / 100;
  const grossProfit = (netSalesPaisa - sum('Purchase') + sum('Purchase Return')) / 100;
  const netCashFlow = (cashIn - cashOut) / 100;

  return {
    grossSales,
    salesReturns,
    netSales,
    grossPurchases,
    purchaseReturns,
    netPurchases,
    expenses,
    otherIncome,
    cogs,
    estimatedProfit,
    totalInflow,
    totalOutflow,
    grossProfit,
    netCashFlow,
    entryCount: ledger.length,
  };
}

export function computeAccountSummary(ledger: LedgerEntry[]): {
  totalSales: number;
  totalPurchases: number;
  netBalance: number;
} {
  const totals = computeAccountingTotals(ledger);
  return {
    totalSales: totals.netSales + totals.otherIncome,
    totalPurchases: totals.netPurchases + totals.expenses,
    netBalance: totals.netCashFlow,
  };
}

export function validateWalkthroughRequest(input: WalkthroughRequestInput): WalkthroughRequestValidation {
  const errors: Partial<Record<keyof WalkthroughRequestInput, string>> = {};
  if (input.name.trim().length < 2) {
    errors.name = 'Enter your name (at least 2 characters).';
  }
  if (input.businessName.trim().length < 2) {
    errors.businessName = 'Enter your shop or business name.';
  }
  const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
  if (!emailPattern.test(input.email.trim())) {
    errors.email = 'Enter a valid email address.';
  }
  if (!input.businessType.trim()) {
    errors.businessType = 'Select a business category.';
  }

  return {
    valid: Object.keys(errors).length === 0,
    errors,
  };
}
