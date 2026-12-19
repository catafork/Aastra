import type {
  AastraWorkspaceState,
  InvoiceLineItem,
  SupplierQuote,
} from '../utils/aastraEngine';

export const INITIAL_WORKSPACE_STATE: AastraWorkspaceState = {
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
      preview: 'Confirming if you need 40 tins of Mustard Oil at ₹1,340 each.',
      time: '10:14 AM',
      status: 'Needs reply',
    },
    {
      id: 'msg-2',
      channel: 'email',
      sender: 'Kaveri Wholesale',
      subject: 'Revised price sheet — December',
      preview: 'Brass filter sets reduced to ₹390/unit for orders above 15 sets.',
      time: '09:32 AM',
      status: 'Draft ready',
    },
    {
      id: 'msg-3',
      channel: 'local',
      sender: 'Front Counter Desk',
      subject: 'Evening cash reconciliation',
      preview: 'Drawer closed at ₹18,400 — matches voice-logged sales records.',
      time: 'Yesterday',
      status: 'Sent',
    },
    {
      id: 'msg-4',
      channel: 'local',
      sender: 'Warehouse Supervisor',
      subject: 'Packaging jar repeat order',
      preview: 'Low shelf alert on borosilicate jars — reserve 12 packs for Monday?',
      time: 'Yesterday',
      status: 'Needs reply',
    },
  ],
};

export const SUPPLIER_QUOTES: SupplierQuote[] = [
  {
    id: 'sup-1',
    item: 'Brass Coffee Filter Set',
    supplier: 'Kaveri Wholesale',
    unitPrice: 390,
    deliveryDays: 2,
    minOrder: 15,
  },
  {
    id: 'sup-2',
    item: 'Brass Coffee Filter Set',
    supplier: 'Deccan Metalworks',
    unitPrice: 418,
    deliveryDays: 1,
    minOrder: 10,
  },
  {
    id: 'sup-3',
    item: 'Brass Coffee Filter Set',
    supplier: 'Bharat Supply',
    unitPrice: 445,
    deliveryDays: 3,
    minOrder: 12,
  },
];

export const SAMPLE_INVOICE_LINES: InvoiceLineItem[] = [
  {
    id: 'line-1',
    sku: 'SKU-OIL-01',
    description: 'Cold-Pressed Mustard Oil (15L)',
    qty: 8,
    unitPrice: 1340,
    statedTotal: 11360, // intentional ₹640 math discrepancy (8 * 1340 = 10720)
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
    statedTotal: 2680, // intentional duplicate SKU line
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

export const QUICK_COMMANDS = [
  { id: 'cmd-stock', label: 'Check low stock', prompt: 'Check which items are low in stock' },
  { id: 'cmd-sale', label: 'Log ₹14,500 sale', prompt: 'Record a ₹14,500 counter sale' },
  { id: 'cmd-email', label: 'Draft email reply', prompt: 'Draft email reply to Metro Traders' },
  { id: 'cmd-price', label: 'Compare supplier prices', prompt: 'Compare supplier prices for filters' },
  { id: 'cmd-inv', label: 'Scan supplier invoice', prompt: 'Scan printed invoice for errors' },
];

export const BUSINESS_STORIES = [
  {
    id: 'story-1',
    name: 'Arjun Nair',
    role: 'Owner, Malabar Provision Store',
    avatar: '/src/assets/images/aastra_avatar_one_1797681710894.jpg',
    quote:
      'Instead of flipping between a spreadsheet, email inbox, and a billing app while customers wait, I just ask AASTRA what is running low and approve the reorder.',
  },
  {
    id: 'story-2',
    name: 'Meera Kulkarni',
    role: 'Founder, Morning Fold Café',
    avatar: '/src/assets/images/aastra_avatar_two_1797681711973.jpg',
    quote:
      'Snapping printed vendor invoices catches duplicate line charges before we pay them, and the structured ledger made our working-capital application painless.',
  },
  {
    id: 'story-3',
    name: 'Rohan Deshmukh',
    role: 'Director, Deccan Hardware Supply',
    avatar: '/src/assets/images/aastra_avatar_three_1797681713293.jpg',
    quote:
      'Everything stays on our office desktop with no monthly per-seat AI bills, and nothing ever sends or modifies stock until we explicitly say yes.',
  },
];
