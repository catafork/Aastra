import {
  collection,
  deleteDoc,
  doc,
  getDoc,
  getDocs,
  limit,
  orderBy,
  query,
  serverTimestamp,
  setDoc,
  updateDoc,
  where,
  writeBatch,
  type Timestamp,
} from 'firebase/firestore';
import { db, handleFirestoreError, OperationType } from './firebase';
import type {
  BusinessMessage,
  ChannelType,
  InventoryItem,
  LedgerEntry,
  SupplierQuote,
} from '../utils/aastraEngine';
import {
  clampNumber,
  clampString,
  FIELD_LIMITS,
  MAX_DELIVERY_DAYS,
  MAX_MIN_ORDER,
  MAX_MONEY,
  MAX_STOCK,
  sanitizeId,
  sanitizeSku,
  sanitizeUsername,
  type BusinessType,
} from '../utils/validation';

export interface BusinessProfile {
  ownerId: string;
  username: string;
  businessName: string;
  ownerName: string;
  businessType: BusinessType;
  createdAt?: Timestamp | null;
  updatedAt?: Timestamp | null;
}

export interface WalkthroughInput {
  name: string;
  businessName: string;
  email: string;
  businessType: string;
}

export async function fetchBusinessProfile(uid: string): Promise<BusinessProfile | null> {
  const path = `businesses/${uid}`;
  try {
    const snap = await getDoc(doc(db, 'businesses', uid));
    if (!snap.exists()) return null;
    return snap.data() as BusinessProfile;
  } catch (error) {
    handleFirestoreError(error, OperationType.GET, path);
  }
}

export async function createBusinessProfile(
  uid: string,
  input: {
    username: string;
    businessName: string;
    ownerName: string;
    businessType: BusinessType;
  }
): Promise<BusinessProfile> {
  const path = `businesses/${uid}`;
  const payload = {
    ownerId: uid,
    username: sanitizeUsername(input.username),
    businessName: clampString(input.businessName, FIELD_LIMITS.businessName.max),
    ownerName: clampString(input.ownerName, FIELD_LIMITS.ownerName.max),
    businessType: input.businessType,
    createdAt: serverTimestamp(),
    updatedAt: serverTimestamp(),
  };
  try {
    await setDoc(doc(db, 'businesses', uid), payload);
    return {
      ownerId: payload.ownerId,
      username: payload.username,
      businessName: payload.businessName,
      ownerName: payload.ownerName,
      businessType: payload.businessType,
    };
  } catch (error) {
    handleFirestoreError(error, OperationType.CREATE, path);
  }
}

export async function updateBusinessProfile(
  uid: string,
  updates: {
    username: string;
    businessName: string;
    ownerName: string;
    businessType: BusinessType;
  }
): Promise<void> {
  const path = `businesses/${uid}`;
  try {
    await updateDoc(doc(db, 'businesses', uid), {
      username: sanitizeUsername(updates.username),
      businessName: clampString(updates.businessName, FIELD_LIMITS.businessName.max),
      ownerName: clampString(updates.ownerName, FIELD_LIMITS.ownerName.max),
      businessType: updates.businessType,
      updatedAt: serverTimestamp(),
    });
  } catch (error) {
    handleFirestoreError(error, OperationType.UPDATE, path);
  }
}

export async function fetchWorkspaceData(uid: string): Promise<{
  inventory: InventoryItem[];
  ledger: LedgerEntry[];
  messages: BusinessMessage[];
  suppliers: SupplierQuote[];
}> {
  const base = `businesses/${uid}`;
  const [invSnap, ledSnap, msgSnap, supSnap] = await Promise.all([
    getDocs(
      query(
        collection(db, 'businesses', uid, 'inventory'),
        where('ownerId', '==', uid),
        limit(50)
      )
    ).catch((err) => handleFirestoreError(err, OperationType.LIST, `${base}/inventory`)),
    getDocs(
      query(
        collection(db, 'businesses', uid, 'ledger'),
        where('ownerId', '==', uid),
        orderBy('createdAt', 'desc'),
        limit(50)
      )
    ).catch((err) => handleFirestoreError(err, OperationType.LIST, `${base}/ledger`)),
    getDocs(
      query(
        collection(db, 'businesses', uid, 'messages'),
        where('ownerId', '==', uid),
        orderBy('createdAt', 'desc'),
        limit(40)
      )
    ).catch((err) => handleFirestoreError(err, OperationType.LIST, `${base}/messages`)),
    getDocs(
      query(
        collection(db, 'businesses', uid, 'suppliers'),
        where('ownerId', '==', uid),
        limit(40)
      )
    ).catch((err) => handleFirestoreError(err, OperationType.LIST, `${base}/suppliers`)),
  ]);

  const inventory: InventoryItem[] = invSnap.docs.map((d) => {
    const data = d.data();
    return {
      id: d.id,
      sku: String(data.sku ?? ''),
      name: String(data.name ?? ''),
      category: String(data.category ?? ''),
      stock: Number(data.stock ?? 0),
      reorderAt: Number(data.reorderAt ?? 0),
      unitPrice: Number(data.unitPrice ?? 0),
      supplier: String(data.supplier ?? ''),
    };
  });

  const ledger: LedgerEntry[] = ledSnap.docs.map((d) => {
    const data = d.data();
    return {
      id: d.id,
      date: String(data.dateLabel ?? 'Today'),
      description: String(data.description ?? ''),
      category: (data.category as LedgerEntry['category']) ?? 'Sale',
      amount: Number(data.amount ?? 0),
      source: (data.source as LedgerEntry['source']) ?? 'Manual',
    };
  });

  const messages: BusinessMessage[] = msgSnap.docs.map((d) => {
    const data = d.data();
    return {
      id: d.id,
      channel: (data.channel as ChannelType) ?? 'email',
      sender: String(data.sender ?? ''),
      subject: String(data.subject ?? ''),
      preview: String(data.preview ?? ''),
      time: formatRelativeLabel(data.createdAt as Timestamp | undefined),
      status: (data.status as BusinessMessage['status']) ?? 'Needs reply',
    };
  });

  const suppliers: SupplierQuote[] = supSnap.docs.map((d) => {
    const data = d.data();
    return {
      id: d.id,
      item: String(data.item ?? ''),
      supplier: String(data.supplier ?? ''),
      unitPrice: Number(data.unitPrice ?? 0),
      deliveryDays: Number(data.deliveryDays ?? 1),
      minOrder: Number(data.minOrder ?? 1),
    };
  });

  return { inventory, ledger, messages, suppliers };
}

function formatRelativeLabel(ts: Timestamp | undefined): string {
  if (!ts || typeof ts.toDate !== 'function') return 'Recent';
  const date = ts.toDate();
  return date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
}

export async function addInventoryItem(
  uid: string,
  item: Omit<InventoryItem, 'id'>
): Promise<InventoryItem> {
  const id = sanitizeId('inv');
  const path = `businesses/${uid}/inventory/${id}`;
  const cleanSku = sanitizeSku(item.sku || item.name);
  const safeSku = cleanSku.length >= 2 ? cleanSku : `SKU-${Date.now().toString(36).slice(-4).toUpperCase()}`;
  const payload = {
    ownerId: uid,
    sku: safeSku,
    name: clampString(item.name, FIELD_LIMITS.itemName.max),
    category: clampString(item.category || 'General', FIELD_LIMITS.category.max),
    stock: Math.round(clampNumber(item.stock, 0, MAX_STOCK)),
    reorderAt: Math.round(clampNumber(item.reorderAt, 0, MAX_STOCK)),
    unitPrice: Math.round(clampNumber(item.unitPrice, 0, MAX_MONEY) * 100) / 100,
    supplier: clampString(item.supplier || 'Local Supplier', FIELD_LIMITS.supplier.max),
    createdAt: serverTimestamp(),
    updatedAt: serverTimestamp(),
  };
  try {
    await setDoc(doc(db, 'businesses', uid, 'inventory', id), payload);
    return {
      id,
      sku: payload.sku,
      name: payload.name,
      category: payload.category,
      stock: payload.stock,
      reorderAt: payload.reorderAt,
      unitPrice: payload.unitPrice,
      supplier: payload.supplier,
    };
  } catch (error) {
    handleFirestoreError(error, OperationType.CREATE, path);
  }
}

export async function updateInventoryStock(
  uid: string,
  itemId: string,
  stock: number
): Promise<void> {
  const path = `businesses/${uid}/inventory/${itemId}`;
  try {
    await updateDoc(doc(db, 'businesses', uid, 'inventory', itemId), {
      stock: Math.round(clampNumber(stock, 0, MAX_STOCK)),
      updatedAt: serverTimestamp(),
    });
  } catch (error) {
    handleFirestoreError(error, OperationType.UPDATE, path);
  }
}

export async function deleteInventoryItem(uid: string, itemId: string): Promise<void> {
  const path = `businesses/${uid}/inventory/${itemId}`;
  try {
    await deleteDoc(doc(db, 'businesses', uid, 'inventory', itemId));
  } catch (error) {
    handleFirestoreError(error, OperationType.DELETE, path);
  }
}

export async function addLedgerEntry(
  uid: string,
  entry: Omit<LedgerEntry, 'id'>
): Promise<LedgerEntry> {
  const id = sanitizeId('tx');
  const path = `businesses/${uid}/ledger/${id}`;
  const payload = {
    ownerId: uid,
    description: clampString(entry.description, FIELD_LIMITS.description.max),
    category: entry.category,
    amount: Math.round(clampNumber(entry.amount, 1, MAX_MONEY) * 100) / 100,
    source: entry.source,
    dateLabel: clampString(entry.date || 'Today', FIELD_LIMITS.dateLabel.max),
    createdAt: serverTimestamp(),
  };
  try {
    await setDoc(doc(db, 'businesses', uid, 'ledger', id), payload);
    return {
      id,
      date: payload.dateLabel,
      description: payload.description,
      category: payload.category,
      amount: payload.amount,
      source: payload.source,
    };
  } catch (error) {
    handleFirestoreError(error, OperationType.CREATE, path);
  }
}

export async function deleteLedgerEntry(uid: string, entryId: string): Promise<void> {
  const path = `businesses/${uid}/ledger/${entryId}`;
  try {
    await deleteDoc(doc(db, 'businesses', uid, 'ledger', entryId));
  } catch (error) {
    handleFirestoreError(error, OperationType.DELETE, path);
  }
}

export async function addBusinessMessage(
  uid: string,
  msg: Omit<BusinessMessage, 'id' | 'time'>
): Promise<BusinessMessage> {
  const id = sanitizeId('msg');
  const path = `businesses/${uid}/messages/${id}`;
  const payload = {
    ownerId: uid,
    channel: msg.channel,
    sender: clampString(msg.sender, FIELD_LIMITS.sender.max),
    subject: clampString(msg.subject, FIELD_LIMITS.subject.max),
    preview: clampString(msg.preview, FIELD_LIMITS.preview.max),
    status: msg.status,
    createdAt: serverTimestamp(),
    updatedAt: serverTimestamp(),
  };
  try {
    await setDoc(doc(db, 'businesses', uid, 'messages', id), payload);
    return {
      id,
      channel: payload.channel,
      sender: payload.sender,
      subject: payload.subject,
      preview: payload.preview,
      time: 'Today',
      status: payload.status,
    };
  } catch (error) {
    handleFirestoreError(error, OperationType.CREATE, path);
  }
}

export async function updateMessageStatus(
  uid: string,
  messageId: string,
  status: BusinessMessage['status']
): Promise<void> {
  const path = `businesses/${uid}/messages/${messageId}`;
  try {
    await updateDoc(doc(db, 'businesses', uid, 'messages', messageId), {
      status,
      updatedAt: serverTimestamp(),
    });
  } catch (error) {
    handleFirestoreError(error, OperationType.UPDATE, path);
  }
}

export async function deleteBusinessMessage(uid: string, messageId: string): Promise<void> {
  const path = `businesses/${uid}/messages/${messageId}`;
  try {
    await deleteDoc(doc(db, 'businesses', uid, 'messages', messageId));
  } catch (error) {
    handleFirestoreError(error, OperationType.DELETE, path);
  }
}

export async function addSupplierQuote(
  uid: string,
  quote: Omit<SupplierQuote, 'id'>
): Promise<SupplierQuote> {
  const id = sanitizeId('sup');
  const path = `businesses/${uid}/suppliers/${id}`;
  const payload = {
    ownerId: uid,
    item: clampString(quote.item, FIELD_LIMITS.itemName.max),
    supplier: clampString(quote.supplier, FIELD_LIMITS.supplierMin2.max),
    unitPrice: Math.round(clampNumber(quote.unitPrice, 1, MAX_MONEY) * 100) / 100,
    deliveryDays: Math.round(clampNumber(quote.deliveryDays, 0, MAX_DELIVERY_DAYS)),
    minOrder: Math.round(clampNumber(quote.minOrder, 1, MAX_MIN_ORDER)),
    createdAt: serverTimestamp(),
    updatedAt: serverTimestamp(),
  };
  try {
    await setDoc(doc(db, 'businesses', uid, 'suppliers', id), payload);
    return {
      id,
      item: payload.item,
      supplier: payload.supplier,
      unitPrice: payload.unitPrice,
      deliveryDays: payload.deliveryDays,
      minOrder: payload.minOrder,
    };
  } catch (error) {
    handleFirestoreError(error, OperationType.CREATE, path);
  }
}

export async function deleteSupplierQuote(uid: string, quoteId: string): Promise<void> {
  const path = `businesses/${uid}/suppliers/${quoteId}`;
  try {
    await deleteDoc(doc(db, 'businesses', uid, 'suppliers', quoteId));
  } catch (error) {
    handleFirestoreError(error, OperationType.DELETE, path);
  }
}

/**
 * Explicit user-triggered starter template (writes exactly 9 documents in one batch).
 * Never called automatically on mount or empty snapshots.
 */
export async function loadStarterBusinessRecords(uid: string): Promise<void> {
  const path = `businesses/${uid}`;
  const batch = writeBatch(db);
  const now = serverTimestamp();

  const starterInventory = [
    {
      id: sanitizeId('inv'),
      sku: 'SKU-OIL-01',
      name: 'Cold-Pressed Mustard Oil (15L)',
      category: 'Pantry',
      stock: 6,
      reorderAt: 10,
      unitPrice: 1340,
      supplier: 'Metro Traders',
    },
    {
      id: sanitizeId('inv'),
      sku: 'SKU-COF-04',
      name: 'Single-Origin Roast Beans (1kg)',
      category: 'Beverage',
      stock: 28,
      reorderAt: 12,
      unitPrice: 680,
      supplier: 'Malabar Roasters',
    },
    {
      id: sanitizeId('inv'),
      sku: 'SKU-FLT-09',
      name: 'Brass Coffee Filter Set',
      category: 'Hardware',
      stock: 4,
      reorderAt: 8,
      unitPrice: 390,
      supplier: 'Kaveri Wholesale',
    },
  ];
  for (const row of starterInventory) {
    batch.set(doc(db, 'businesses', uid, 'inventory', row.id), {
      ownerId: uid,
      sku: row.sku,
      name: row.name,
      category: row.category,
      stock: row.stock,
      reorderAt: row.reorderAt,
      unitPrice: row.unitPrice,
      supplier: row.supplier,
      createdAt: now,
      updatedAt: now,
    });
  }

  const starterLedger = [
    {
      id: sanitizeId('tx'),
      description: 'Counter sales — Morning shift',
      category: 'Sale',
      amount: 24500,
      source: 'Voice',
      dateLabel: 'Today',
    },
    {
      id: sanitizeId('tx'),
      description: 'Damaged jar refund — Walk-in customer',
      category: 'Sales Return',
      amount: 1080,
      source: 'Manual',
      dateLabel: 'Today',
    },
    {
      id: sanitizeId('tx'),
      description: 'Malabar Roasters — Coffee bean restock',
      category: 'Purchase',
      amount: 13600,
      source: 'Invoice OCR',
      dateLabel: 'Yesterday',
    },
    {
      id: sanitizeId('tx'),
      description: 'Returned cracked filter pack — Kaveri',
      category: 'Purchase Return',
      amount: 1560,
      source: 'Manual',
      dateLabel: 'Yesterday',
    },
    {
      id: sanitizeId('tx'),
      description: 'Shop electricity bill — December',
      category: 'Expense',
      amount: 2400,
      source: 'Manual',
      dateLabel: '17 Dec',
    },
  ];
  for (const row of starterLedger) {
    batch.set(doc(db, 'businesses', uid, 'ledger', row.id), {
      ownerId: uid,
      description: row.description,
      category: row.category,
      amount: row.amount,
      source: row.source,
      dateLabel: row.dateLabel,
      createdAt: now,
    });
  }

  const starterMessages = [
    {
      id: sanitizeId('msg'),
      channel: 'email',
      sender: 'Metro Traders',
      subject: 'Friday oil delivery slot',
      preview: 'Confirming if you need 40 tins of Mustard Oil at ₹1,340 each.',
      status: 'Needs reply',
    },
  ];
  for (const row of starterMessages) {
    batch.set(doc(db, 'businesses', uid, 'messages', row.id), {
      ownerId: uid,
      channel: row.channel,
      sender: row.sender,
      subject: row.subject,
      preview: row.preview,
      status: row.status,
      createdAt: now,
      updatedAt: now,
    });
  }

  const starterSuppliers = [
    {
      id: sanitizeId('sup'),
      item: 'Brass Coffee Filter Set',
      supplier: 'Kaveri Wholesale',
      unitPrice: 390,
      deliveryDays: 2,
      minOrder: 15,
    },
  ];
  for (const row of starterSuppliers) {
    batch.set(doc(db, 'businesses', uid, 'suppliers', row.id), {
      ownerId: uid,
      item: row.item,
      supplier: row.supplier,
      unitPrice: row.unitPrice,
      deliveryDays: row.deliveryDays,
      minOrder: row.minOrder,
      createdAt: now,
      updatedAt: now,
    });
  }

  try {
    await batch.commit();
  } catch (error) {
    handleFirestoreError(error, OperationType.WRITE, path);
  }
}

export async function submitWalkthroughRequest(input: WalkthroughInput): Promise<void> {
  const id = sanitizeId('req');
  const path = `walkthroughRequests/${id}`;
  try {
    await setDoc(doc(db, 'walkthroughRequests', id), {
      name: clampString(input.name, FIELD_LIMITS.ownerName.max),
      businessName: clampString(input.businessName, FIELD_LIMITS.businessName.max),
      email: clampString(input.email.toLowerCase(), FIELD_LIMITS.email.max),
      businessType: input.businessType,
      createdAt: serverTimestamp(),
    });
  } catch (error) {
    handleFirestoreError(error, OperationType.CREATE, path);
  }
}
