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
  id: string;
  name: string;
  role: PartyRole;
  phone: string;
  note: string;
  isFavorite: boolean;
}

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
  date: string;
  description: string;
  category: LedgerCategory;
  amount: number;
  source: 'Voice' | 'Invoice OCR' | 'Manual';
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
    id: 'cmd-sale-natural',
    group: 'Sales',
    phrase: 'Aastra Ram bought 3 packets of biscuits from us',
    description: 'Logs a Sale for Ram, links Ram to your Customers list, and calculates total from stock price (or asks you to confirm amount).',
    resultCategory: 'Sale',
  },
  {
    id: 'cmd-sale-price',
    group: 'Sales',
    phrase: 'Aastra Priya bought 2 kg sugar for 120',
    description: 'Logs a ₹120 Sale linked directly to customer Priya with quantity noted.',
    resultCategory: 'Sale',
  },
  {
    id: 'cmd-sale-quick',
    group: 'Sales',
    phrase: 'Aastra log 2500 sale for tea counter',
    description: 'Quickly records a counter Sale without naming a specific customer.',
    resultCategory: 'Sale',
  },
  {
    id: 'cmd-sales-return-natural',
    group: 'Returns',
    phrase: 'Aastra Ram returned 1 packet of biscuits',
    description: 'Logs a Sales Return linked to Ram so your net sales stay accurate.',
    resultCategory: 'Sales Return',
  },
  {
    id: 'cmd-sales-return-amt',
    group: 'Returns',
    phrase: 'Aastra record 1200 sales return from Ravi',
    description: 'Records a ₹1,200 customer refund under Sales Return.',
    resultCategory: 'Sales Return',
  },
  {
    id: 'cmd-purchase-return',
    group: 'Returns',
    phrase: 'Aastra returned 2 jars to Kaveri Wholesale for 800',
    description: 'Logs an ₹800 Purchase Return linked to retailer Kaveri Wholesale.',
    resultCategory: 'Purchase Return',
  },
  {
    id: 'cmd-purchase-natural',
    group: 'Purchases',
    phrase: 'Aastra we bought 10 boxes of tea from Metro Traders for 4500',
    description: 'Logs a ₹4,500 Purchase from retailer Metro Traders and adds them to your Parties list.',
    resultCategory: 'Purchase',
  },
  {
    id: 'cmd-purchase-quick',
    group: 'Purchases',
    phrase: 'Aastra purchase 3000 from Malabar Roasters',
    description: 'Records a supplier restock bill under Purchases.',
    resultCategory: 'Purchase',
  },
  {
    id: 'cmd-expense-paid',
    group: 'Expenses & Income',
    phrase: 'Aastra paid 2400 for electricity bill',
    description: 'Logs a ₹2,400 shop operating expense.',
    resultCategory: 'Expense',
  },
  {
    id: 'cmd-expense-repair',
    group: 'Expenses & Income',
    phrase: 'Aastra add 650 shop repair expense',
    description: 'Records maintenance or utility spend under Expenses.',
    resultCategory: 'Expense',
  },
  {
    id: 'cmd-other-income',
    group: 'Expenses & Income',
    phrase: 'Aastra received 1500 other income rebate',
    description: 'Records supplier rebates, commissions, or extra business income.',
    resultCategory: 'Other Income',
  },
  {
    id: 'cmd-fav-customer',
    group: 'Favorites',
    phrase: 'Aastra mark Ram as favorite',
    description: 'Tags Ram with a star as a Favorite customer/retailer so repeat buyers stay on top.',
    resultCategory: 'Favorite',
  },
  {
    id: 'cmd-fav-retailer',
    group: 'Favorites',
    phrase: 'Aastra favorite Metro Traders retailer',
    description: 'Adds or stars Metro Traders as a Favorite Retailer.',
    resultCategory: 'Favorite',
  },
  {
    id: 'cmd-stock-check',
    group: 'Stock',
    phrase: 'Aastra check low stock',
    description: 'Reads out every product currently at or below its reorder limit.',
    resultCategory: 'Stock Alert',
  },
  {
    id: 'cmd-price-check',
    group: 'Stock',
    phrase: 'Aastra check supplier prices',
    description: 'Finds your lowest available supplier quote on record.',
    resultCategory: 'Price Check',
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
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(amount);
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
    cleaned.match(/(?:₹|rs\.?|inr|\$|for|worth|at|total)\s*(?:₹|rs\.?|inr|\$)?\s*(\d{1,9}(?:\.\d{1,2})?)/i) ||
    cleaned.match(/(\d{1,9}(?:\.\d{1,2})?)\s*(?:rupees?|rs\.?|inr)/i);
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
    .replace(/(?:₹|rs\.?|inr|\$)\s*[\d,]+(?:\.\d+)?/gi, '')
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
    /^(?:we|i)\s+(?:bought|purchased|ordered)\s+(?:(\d+)\s+([a-z]+)\s+(?:of\s+)?)?(.+?)\s+from\s+([a-z][a-z\s.'-]{1,40}?)(?:\s+(?:for|at|worth)\s+(?:₹|rs\.?\s*)?([\d,]+(?:\.\d+)?))?[.!?]?$/i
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
    /^(?:we\s+|i\s+)?returned\s+(?:(\d+)\s+([a-z]+)\s+(?:of\s+)?)?(.+?)\s+to\s+([a-z][a-z\s.'-]{1,40}?)(?:\s+(?:for|at|worth)\s+(?:₹|rs\.?\s*)?([\d,]+(?:\.\d+)?))?[.!?]?$/i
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
    /^([a-z][a-z\s.'-]{1,35}?)\s+(?:bought|purchased|took|ordered)\s+(?:(\d+)\s+([a-z]+)\s+(?:of\s+)?)?(.+?)(?:\s+from\s+us)?(?:\s+(?:for|at|worth)\s+(?:₹|rs\.?\s*)?([\d,]+(?:\.\d+)?))?(?:\s+from\s+us)?[.!?]?$/i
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
    /^([a-z][a-z\s.'-]{1,35}?)\s+returned\s+(?:(\d+)\s+([a-z]+)\s+(?:of\s+)?)?(.+?)(?:\s+(?:for|at|worth)\s+(?:₹|rs\.?\s*)?([\d,]+(?:\.\d+)?))?[.!?]?$/i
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

  // 12) General Sale ("Record a ₹14,500 counter sale")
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
      'Kaveri Wholesale offers the lowest Brass Filter Set quote at ₹390/unit (2-day delivery).';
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
      'Printed invoice #INV-2048 has 1 math mismatch (₹640 overcharge) and 1 duplicate item. Approve to save the corrected total of ₹18,240.';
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
        summary: 'Removes duplicate line and corrects ₹640 math error before recording Purchase.',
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
    'Try saying: "Aastra Ram bought 3 packets of biscuits from us", "Aastra paid 2400 for electricity bill", "Aastra mark Ram as favorite", or open the Commands tab for every phrase.';
  return {
    intent: 'unknown',
    userPrompt: prompt,
    cleanedPrompt: cleaned,
    wakeWordDetected,
    assistantReply: fallback,
    spokenText: 'Check the Commands tab for phrases I understand, or try saying Ram bought 3 packets of biscuits from us.',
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

export function computeAccountingTotals(ledger: LedgerEntry[]): AccountingTotals {
  let grossSales = 0;
  let salesReturns = 0;
  let grossPurchases = 0;
  let purchaseReturns = 0;
  let expenses = 0;
  let otherIncome = 0;

  for (const entry of ledger) {
    switch (entry.category) {
      case 'Sale':
        grossSales += entry.amount;
        break;
      case 'Sales Return':
        salesReturns += entry.amount;
        break;
      case 'Purchase':
        grossPurchases += entry.amount;
        break;
      case 'Purchase Return':
        purchaseReturns += entry.amount;
        break;
      case 'Expense':
        expenses += entry.amount;
        break;
      case 'Other Income':
        otherIncome += entry.amount;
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
    netSales,
    grossPurchases,
    purchaseReturns,
    netPurchases,
    expenses,
    otherIncome,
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
