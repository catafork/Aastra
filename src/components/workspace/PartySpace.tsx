import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  CheckCircle2,
  CreditCard,
  Mail,
  MapPin,
  Pencil,
  Phone,
  Plus,
  Search,
  Sparkles,
  Star,
  X,
} from 'lucide-react';
import {
  apiAddLedgerEntry,
  apiFetchPartyDetail,
  apiRecordPartyPayment,
  apiUpdateParty,
  type CustomerSpaceLedgerEntry,
  type PartyDetailResponse,
} from '../../lib/apiClient';
import {
  formatCurrency,
  type InventoryItem,
  type LedgerEntry,
  type PartyContact,
  type PartyRole,
} from '../../utils/aastraEngine';

interface Props {
  party: PartyContact;
  inventory: InventoryItem[];
  ledger: LedgerEntry[];
  refreshTick: number;
  onClose: () => void;
  onRefreshWorkspace: () => Promise<void>;
  onAskAastra: (party: PartyContact) => void;
}

type InlinePanel = 'none' | 'sale' | 'payment' | 'edit';

interface NormalizedHistoryItem {
  key: string;
  date: string;
  sortTs: number;
  label: string;
  badgeClass: string;
  totalAmount: number;
  paidAmount: number;
  balanceAdded: number;
  notes: string;
  items: Array<{
    name: string;
    unit?: string;
    quantity: number;
    unit_price: number;
    total: number;
  }>;
  isSale: boolean;
}

function formatEntryDate(iso: string): string {
  const parsed = Date.parse(iso);
  if (Number.isNaN(parsed)) return iso.slice(0, 10);
  return new Date(parsed).toLocaleDateString('sv-SE', { timeZone: 'Asia/Kathmandu' });
}

function mapLedgerEntryLabel(entryType: CustomerSpaceLedgerEntry['entry_type']): {
  label: string;
  badgeClass: string;
} {
  if (entryType === 'payment') {
    return { label: 'Payment Received', badgeClass: 'bg-[#e8f5ee] text-[#1c5e3a]' };
  }
  if (entryType === 'sale_udharo') {
    return { label: 'Credit / Balance Due', badgeClass: 'bg-[#fdf1e8] text-[#9a4a12]' };
  }
  if (entryType === 'sale_partial') {
    return { label: 'Partial Credit', badgeClass: 'bg-[#fef8e6] text-[#946200]' };
  }
  return { label: 'Paid (Cash)', badgeClass: 'bg-[#e8f5ee] text-[#1c5e3a]' };
}

export function PartySpace({
  party,
  inventory,
  ledger,
  refreshTick,
  onClose,
  onRefreshWorkspace,
  onAskAastra,
}: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [detail, setDetail] = useState<PartyDetailResponse | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(true);
  const [search, setSearch] = useState('');
  const [activePanel, setActivePanel] = useState<InlinePanel>('none');
  const [submitting, setSubmitting] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  // Inline Log Sale state (Paid by default)
  const [saleItemId, setSaleItemId] = useState('');
  const [saleQty, setSaleQty] = useState('1');
  const [salePaymentMode, setSalePaymentMode] = useState<'paid' | 'udharo' | 'partial'>('paid');
  const [salePaidInput, setSalePaidInput] = useState('');

  // Inline Record Payment state
  const [payAmount, setPayAmount] = useState('');
  const [payNotes, setPayNotes] = useState('');

  // Inline Edit Contact state
  const [editName, setEditName] = useState(party.name);
  const [editRole, setEditRole] = useState<PartyRole>(party.role);
  const [editPhone, setEditPhone] = useState(party.phone || '');
  const [editEmail, setEditEmail] = useState(party.email || '');
  const [editAddress, setEditAddress] = useState(party.address || '');
  const [editNote, setEditNote] = useState(party.note || '');

  const activeParty = detail?.party ?? party;
  const totalBought = detail?.totalBought ?? activeParty.totalPurchases ?? 0;
  const totalPaid = detail?.totalPaid ?? activeParty.totalPaid ?? 0;
  const balanceDue = detail?.balanceDue ?? activeParty.balance ?? 0;
  const orderCount = detail?.orderCount ?? activeParty.orderCount ?? 0;

  const loadDetail = useCallback(async () => {
    try {
      const fresh = await apiFetchPartyDetail(party.id);
      setDetail(fresh);
    } catch {
      // Keep fallback props if transient network hiccup occurs
    } finally {
      setLoadingDetail(false);
    }
  }, [party.id]);

  useEffect(() => {
    const el = dialog.current;
    if (el && !el.open) el.showModal();
    return () => {
      if (el?.open) el.close();
    };
  }, []);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail, refreshTick]);

  // Keep edit form hydrated when party detail loads (unless user is actively editing)
  useEffect(() => {
    if (activePanel !== 'edit') {
      setEditName(activeParty.name);
      setEditRole(activeParty.role);
      setEditPhone(activeParty.phone || '');
      setEditEmail(activeParty.email || '');
      setEditAddress(activeParty.address || '');
      setEditNote(activeParty.note || '');
    }
  }, [activeParty, activePanel]);

  const sellableItems = useMemo(
    () => inventory.filter((item) => item.stock > 0 && item.unitPrice > 0),
    [inventory]
  );

  const selectedInventory = useMemo(
    () => inventory.find((item) => item.id === saleItemId) ?? null,
    [inventory, saleItemId]
  );

  const parsedSaleQty = Number(saleQty);
  const computedSaleTotal =
    selectedInventory && Number.isFinite(parsedSaleQty) && parsedSaleQty > 0
      ? Math.round(parsedSaleQty * selectedInventory.unitPrice * 100) / 100
      : 0;

  // Build unified searchable itemized history from SQLite Customer Space ledger + matching non-ledger txns (returns/purchases)
  const historyRows = useMemo<NormalizedHistoryItem[]>(() => {
    const seenTxIds = new Set<string>();
    const rows: NormalizedHistoryItem[] = [];

    if (detail) {
      for (const entry of detail.ledger) {
        if (entry.transaction_id !== null) {
          seenTxIds.add(`aastra-tx-${entry.transaction_id}`);
        }
        const meta = mapLedgerEntryLabel(entry.entry_type);
        rows.push({
          key: `cl-${entry.id}`,
          date: formatEntryDate(entry.created_at),
          sortTs: Date.parse(entry.created_at) || 0,
          label: meta.label,
          badgeClass: meta.badgeClass,
          totalAmount: entry.total_amount,
          paidAmount: entry.paid_amount,
          balanceAdded: Math.max(0, entry.udharo_delta),
          notes: entry.notes,
          items: entry.items,
          isSale: entry.entry_type !== 'payment',
        });
      }
    }

    const partyNameLower = activeParty.name.trim().toLowerCase();
    for (const entry of ledger) {
      if (seenTxIds.has(entry.id)) continue;
      const matchesParty = entry.customerId
        ? entry.customerId === activeParty.id
        : entry.partyName?.trim().toLowerCase() === partyNameLower;
      if (!matchesParty) continue;
      rows.push({
        key: `tx-${entry.id}`,
        date: entry.date,
        sortTs: Date.parse(entry.date) || 0,
        label: entry.isPayment ? 'Payment Received' : entry.category,
        badgeClass:
          entry.category === 'Sales Return' || entry.category === 'Purchase Return'
            ? 'bg-[#fdf1e8] text-[#9a4a12]'
            : 'bg-[#eaf0f5] text-[#2f4b61]',
        totalAmount: entry.amount,
        paidAmount: entry.paidAmount ?? entry.amount,
        balanceAdded:
          entry.category === 'Sale' ? Math.max(0, entry.amount - (entry.paidAmount ?? entry.amount)) : 0,
        notes: entry.description,
        items: entry.items ?? [],
        isSale: entry.category === 'Sale',
      });
    }

    return rows.sort((a, b) => b.sortTs - a.sortTs);
  }, [detail, ledger, activeParty.id, activeParty.name]);

  const visibleHistory = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return historyRows;
    return historyRows.filter((row) => {
      const haystack = [
        row.date,
        row.label,
        row.notes,
        String(row.totalAmount),
        ...row.items.flatMap((line) => [line.name, line.unit || '', String(line.quantity)]),
      ]
        .join(' ')
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [historyRows, search]);

  const openPanel = (panel: InlinePanel) => {
    setActionError(null);
    setActionNotice(null);
    if (activePanel === panel) {
      setActivePanel('none');
      return;
    }
    if (panel === 'payment') {
      setPayAmount(balanceDue > 0 ? String(balanceDue) : '');
      setPayNotes('');
    } else if (panel === 'sale') {
      if (!saleItemId && sellableItems.length > 0) {
        setSaleItemId(sellableItems[0].id);
      }
      setSaleQty('1');
      setSalePaymentMode('paid');
      setSalePaidInput('');
    } else if (panel === 'edit') {
      setEditName(activeParty.name);
      setEditRole(activeParty.role);
      setEditPhone(activeParty.phone || '');
      setEditEmail(activeParty.email || '');
      setEditAddress(activeParty.address || '');
      setEditNote(activeParty.note || '');
    }
    setActivePanel(panel);
  };

  const handleToggleFavorite = async () => {
    setSubmitting(true);
    setActionError(null);
    try {
      const updated = await apiUpdateParty(activeParty.id, {
        isFavorite: !activeParty.isFavorite,
      });
      setDetail((prev) => (prev ? { ...prev, party: updated } : prev));
      setActionNotice(
        updated.isFavorite ? `Added ${updated.name} to Favourites.` : `Removed ${updated.name} from Favourites.`
      );
      await onRefreshWorkspace();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not update favourite status.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleLogSale = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionError(null);
    if (!selectedInventory) {
      setActionError('Choose an inventory item to sell.');
      return;
    }
    if (!Number.isFinite(parsedSaleQty) || parsedSaleQty <= 0) {
      setActionError('Enter a valid quantity greater than zero.');
      return;
    }
    if (parsedSaleQty > selectedInventory.stock) {
      setActionError(
        `Only ${selectedInventory.stock} ${selectedInventory.unit || 'units'} of ${selectedInventory.name} available in stock.`
      );
      return;
    }
    let paidAmount: number | undefined;
    if (salePaymentMode === 'partial') {
      const parsedPaid = Number(salePaidInput);
      if (!Number.isFinite(parsedPaid) || parsedPaid <= 0 || parsedPaid >= computedSaleTotal) {
        setActionError('Partial payment must be between Rs. 0 and the sale total.');
        return;
      }
      paidAmount = parsedPaid;
    }

    setSubmitting(true);
    try {
      const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Kathmandu' });
      await apiAddLedgerEntry({
        description: selectedInventory.name,
        category: 'Sale',
        amount: computedSaleTotal,
        source: 'Manual',
        date: today,
        partyName: activeParty.name,
        partyRole: activeParty.role,
        inventoryId: selectedInventory.id,
        quantity: parsedSaleQty,
        paymentStatus: salePaymentMode,
        paidAmount,
      });
      await Promise.all([loadDetail(), onRefreshWorkspace()]);
      setActivePanel('none');
      setSaleQty('1');
      setSalePaymentMode('paid');
      setSalePaidInput('');
      setActionNotice(
        `Recorded sale of ${parsedSaleQty} ${selectedInventory.unit || 'units'} of ${selectedInventory.name} (${formatCurrency(computedSaleTotal)}).`
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not record sale.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRecordPayment = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionError(null);
    const amount = Number(payAmount);
    if (!Number.isFinite(amount) || amount <= 0) {
      setActionError('Enter a positive payment amount.');
      return;
    }
    if (amount > balanceDue) {
      setActionError(`Payment cannot exceed the outstanding balance due of ${formatCurrency(balanceDue)}.`);
      return;
    }

    setSubmitting(true);
    try {
      const fresh = await apiRecordPartyPayment(activeParty.id, {
        amount,
        notes: payNotes.trim(),
      });
      setDetail(fresh);
      await onRefreshWorkspace();
      setActivePanel('none');
      setPayAmount('');
      setPayNotes('');
      setActionNotice(
        `Recorded payment of ${formatCurrency(amount)}. Remaining balance due: ${formatCurrency(fresh.balanceDue)}.`
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not record payment.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleEditContact = async (e: React.FormEvent) => {
    e.preventDefault();
    setActionError(null);
    if (editName.trim().length < 2) {
      setActionError('Name must be at least 2 characters.');
      return;
    }

    setSubmitting(true);
    try {
      const updated = await apiUpdateParty(activeParty.id, {
        name: editName.trim(),
        role: editRole,
        phone: editPhone.trim(),
        email: editEmail.trim(),
        address: editAddress.trim(),
        note: editNote.trim(),
      });
      setDetail((prev) => (prev ? { ...prev, party: updated } : prev));
      await Promise.all([loadDetail(), onRefreshWorkspace()]);
      setActivePanel('none');
      setActionNotice(`Updated contact details for ${updated.name}.`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not update contact.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <dialog
      ref={dialog}
      aria-labelledby="customer-space-title"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === dialog.current) onClose();
      }}
      className="m-auto w-[min(95vw,760px)] max-h-[88dvh] overflow-y-auto rounded-3xl p-5 sm:p-7 bg-white text-[#101b22] shadow-2xl border border-[#dde4ea] backdrop:bg-black/45"
    >
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <h2 id="customer-space-title" className="font-display font-semibold text-[22px] text-[#101b22] truncate">
              {activeParty.name}
            </h2>
            <span
              className={`px-2.5 py-0.5 squircle-btn text-[11.5px] font-medium ${
                activeParty.role === 'Customer'
                  ? 'bg-[#e8f5ee] text-[#1c5e3a]'
                  : 'bg-[#eaf0f5] text-[#2f4b61]'
              }`}
            >
              {activeParty.role}
            </span>
            {activeParty.isFavorite && (
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 squircle-btn text-[11.5px] font-medium bg-[#fef3cc] text-[#8a5a00]">
                <Star className="w-3 h-3 fill-[#d99207] text-[#d99207]" />
                Favourite
              </span>
            )}
          </div>

          <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12.5px] text-[#526370]">
            {activeParty.phone && (
              <span className="inline-flex items-center gap-1">
                <Phone className="w-3.5 h-3.5 text-[#7c8c98]" />
                {activeParty.phone}
              </span>
            )}
            {activeParty.email && (
              <span className="inline-flex items-center gap-1">
                <Mail className="w-3.5 h-3.5 text-[#7c8c98]" />
                {activeParty.email}
              </span>
            )}
            {activeParty.address && (
              <span className="inline-flex items-center gap-1">
                <MapPin className="w-3.5 h-3.5 text-[#7c8c98]" />
                {activeParty.address}
              </span>
            )}
          </div>
          {activeParty.note && (
            <p className="mt-1.5 text-[13px] text-[#455663]">{activeParty.note}</p>
          )}
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            disabled={submitting}
            onClick={() => void handleToggleFavorite()}
            aria-pressed={activeParty.isFavorite}
            title={activeParty.isFavorite ? 'Remove from Favourites' : 'Add to Favourites'}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 squircle-btn text-[12px] font-medium border transition-colors cursor-pointer ${
              activeParty.isFavorite
                ? 'bg-[#fef8e6] border-[#e7c463] text-[#946200]'
                : 'bg-[#f4f7f9] border-[#dfe6ec] text-[#526370] hover:text-[#101b22]'
            }`}
          >
            <Star
              className={`w-3.5 h-3.5 ${
                activeParty.isFavorite ? 'fill-[#d99207] text-[#d99207]' : ''
              }`}
            />
            {activeParty.isFavorite ? 'Starred' : 'Favourite'}
          </button>
          <button
            type="button"
            onClick={() => {
              onAskAastra(activeParty);
              onClose();
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 squircle-btn bg-[#101b22] text-[#cdfa2e] text-[12px] font-semibold hover:bg-[#1e2e3a] transition-colors cursor-pointer"
          >
            <Sparkles className="w-3.5 h-3.5" />
            Ask Aastra
          </button>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close Customer Space"
            className="p-2 rounded-full bg-[#eef2f5] text-[#526370] hover:text-[#101b22] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* 4 Summary KPI Cards */}
      <dl className="my-5 grid grid-cols-2 sm:grid-cols-4 gap-2.5">
        <div className="p-3.5 squircle-md bg-[#f5f8fa] border border-[#e6edf2]">
          <dt className="text-[11.5px] text-[#60717d]">Total Bought</dt>
          <dd className="mt-0.5 font-mono tabular-nums text-[16px] font-semibold text-[#101b22]">
            {formatCurrency(totalBought)}
          </dd>
        </div>
        <div className="p-3.5 squircle-md bg-[#f5f8fa] border border-[#e6edf2]">
          <dt className="text-[11.5px] text-[#60717d]">Total Paid</dt>
          <dd className="mt-0.5 font-mono tabular-nums text-[16px] font-semibold text-[#1c5e3a]">
            {formatCurrency(totalPaid)}
          </dd>
        </div>
        <div
          className={`p-3.5 squircle-md border ${
            balanceDue > 0
              ? 'bg-[#fff8f1] border-[#f2c8a2]'
              : 'bg-[#f3faf6] border-[#cde8d7]'
          }`}
        >
          <dt className="text-[11.5px] text-[#60717d]">Balance Due</dt>
          <dd
            className={`mt-0.5 font-mono tabular-nums text-[16px] font-semibold ${
              balanceDue > 0 ? 'text-[#9a4a12]' : 'text-[#1c5e3a]'
            }`}
          >
            {formatCurrency(balanceDue)}
          </dd>
        </div>
        <div className="p-3.5 squircle-md bg-[#f5f8fa] border border-[#e6edf2]">
          <dt className="text-[11.5px] text-[#60717d]">Order Count</dt>
          <dd className="mt-0.5 font-mono tabular-nums text-[16px] font-semibold text-[#101b22]">
            {orderCount}
          </dd>
        </div>
      </dl>

      {/* Inline Action Trigger Bar */}
      <div className="flex flex-wrap items-center gap-2 mb-4">
        <button
          type="button"
          onClick={() => openPanel('sale')}
          className={`inline-flex items-center gap-1.5 px-3.5 py-2 squircle-sm text-[12.5px] font-medium transition-colors cursor-pointer ${
            activePanel === 'sale'
              ? 'bg-[#101b22] text-white'
              : 'bg-[#eef4f8] text-[#101b22] hover:bg-[#e1ebf2]'
          }`}
        >
          <Plus className="w-3.5 h-3.5" />
          Log Sale
        </button>
        <button
          type="button"
          disabled={balanceDue <= 0}
          onClick={() => openPanel('payment')}
          className={`inline-flex items-center gap-1.5 px-3.5 py-2 squircle-sm text-[12.5px] font-medium transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
            activePanel === 'payment'
              ? 'bg-[#1c5e3a] text-white'
              : 'bg-[#e8f5ee] text-[#1c5e3a] hover:bg-[#d8efe2]'
          }`}
        >
          <CreditCard className="w-3.5 h-3.5" />
          Record Payment
        </button>
        <button
          type="button"
          onClick={() => openPanel('edit')}
          className={`inline-flex items-center gap-1.5 px-3.5 py-2 squircle-sm text-[12.5px] font-medium transition-colors cursor-pointer ${
            activePanel === 'edit'
              ? 'bg-[#101b22] text-white'
              : 'bg-[#f2f5f7] text-[#3e505c] hover:bg-[#e5ecf1]'
          }`}
        >
          <Pencil className="w-3.5 h-3.5" />
          Edit Contact
        </button>
      </div>

      {/* Inline Feedback Banner */}
      {actionError && (
        <div className="mb-4 px-3.5 py-2.5 squircle-sm bg-[#fdf1e8] border border-[#f2c8a2] text-[#9a4a12] text-[12.5px]">
          {actionError}
        </div>
      )}
      {actionNotice && (
        <div className="mb-4 px-3.5 py-2.5 squircle-sm bg-[#e8f5ee] border border-[#c3e6d0] text-[#1c5e3a] text-[12.5px] flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{actionNotice}</span>
        </div>
      )}

      {/* Inline Panel: Log Sale */}
      {activePanel === 'sale' && (
        <form
          onSubmit={handleLogSale}
          className="mb-5 p-4 squircle-md bg-[#f5f8fa] border border-[#dce4eb] space-y-3"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-[13.5px] font-semibold text-[#101b22]">
              Log Sale for {activeParty.name}
            </h3>
            {computedSaleTotal > 0 && (
              <span className="font-mono text-[13px] font-semibold text-[#1c5e3a]">
                Total: {formatCurrency(computedSaleTotal)}
              </span>
            )}
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
            <select
              value={saleItemId}
              onChange={(e) => setSaleItemId(e.target.value)}
              aria-label="Inventory item"
              className="sm:col-span-6 px-3 py-2 squircle-sm bg-white border border-[#d6e0e7] text-[13px]"
            >
              <option value="">Select inventory item...</option>
              {sellableItems.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} ({item.stock} {item.unit || 'units'} · {formatCurrency(item.unitPrice)})
                </option>
              ))}
            </select>
            <input
              type="number"
              min="0.01"
              step="any"
              value={saleQty}
              onChange={(e) => setSaleQty(e.target.value)}
              placeholder="Qty"
              aria-label="Sale quantity"
              className="sm:col-span-2 px-3 py-2 squircle-sm bg-white border border-[#d6e0e7] text-[13px]"
            />
            <select
              value={salePaymentMode}
              onChange={(e) => setSalePaymentMode(e.target.value as 'paid' | 'udharo' | 'partial')}
              aria-label="Payment status"
              className="sm:col-span-4 px-3 py-2 squircle-sm bg-white border border-[#d6e0e7] text-[13px]"
            >
              <option value="paid">Paid (Cash)</option>
              <option value="udharo">Credit / Balance Due</option>
              <option value="partial">Partial Payment</option>
            </select>
          </div>
          {salePaymentMode === 'partial' && (
            <input
              type="number"
              min="0.01"
              step="any"
              value={salePaidInput}
              onChange={(e) => setSalePaidInput(e.target.value)}
              placeholder="Amount paid now in Rs."
              aria-label="Paid amount now"
              className="w-full px-3 py-2 squircle-sm bg-white border border-[#d6e0e7] text-[13px]"
            />
          )}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setActivePanel('none')}
              className="px-3 py-1.5 squircle-sm bg-white border border-[#d6e0e7] text-[12.5px] text-[#526370] cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || !selectedInventory || computedSaleTotal <= 0}
              className="px-4 py-1.5 squircle-sm bg-[#101b22] text-white text-[12.5px] font-medium disabled:opacity-50 cursor-pointer"
            >
              {submitting ? 'Saving...' : 'Save Sale'}
            </button>
          </div>
        </form>
      )}

      {/* Inline Panel: Record Payment */}
      {activePanel === 'payment' && (
        <form
          onSubmit={handleRecordPayment}
          className="mb-5 p-4 squircle-md bg-[#f3faf6] border border-[#cde8d7] space-y-3"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-[13.5px] font-semibold text-[#101b22]">
              Record Balance Payment
            </h3>
            <span className="text-[12.5px] text-[#526370]">
              Outstanding: <strong>{formatCurrency(balanceDue)}</strong>
            </span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
            <input
              type="number"
              min="0.01"
              max={balanceDue}
              step="any"
              value={payAmount}
              onChange={(e) => setPayAmount(e.target.value)}
              placeholder="Amount in Rs."
              aria-label="Payment amount"
              className="sm:col-span-4 px-3 py-2 squircle-sm bg-white border border-[#cde8d7] text-[13px]"
            />
            <input
              type="text"
              value={payNotes}
              onChange={(e) => setPayNotes(e.target.value)}
              placeholder="Note (e.g. Cash received at counter)"
              aria-label="Payment note"
              className="sm:col-span-8 px-3 py-2 squircle-sm bg-white border border-[#cde8d7] text-[13px]"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setActivePanel('none')}
              className="px-3 py-1.5 squircle-sm bg-white border border-[#d6e0e7] text-[12.5px] text-[#526370] cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-1.5 squircle-sm bg-[#1c5e3a] text-white text-[12.5px] font-medium disabled:opacity-50 cursor-pointer"
            >
              {submitting ? 'Recording...' : 'Confirm Payment'}
            </button>
          </div>
        </form>
      )}

      {/* Inline Panel: Edit Contact */}
      {activePanel === 'edit' && (
        <form
          onSubmit={handleEditContact}
          className="mb-5 p-4 squircle-md bg-[#f5f8fa] border border-[#dce4eb] space-y-3"
        >
          <h3 className="text-[13.5px] font-semibold text-[#101b22]">Edit Contact Details</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <input
              type="text"
              value={editName}
              onChange={(e) => setEditName(e.target.value)}
              placeholder="Full name"
              aria-label="Contact name"
              className="px-3 py-2 squircle-sm bg-white border border-[#d6e0e7] text-[13px]"
            />
            <select
              value={editRole}
              onChange={(e) => setEditRole(e.target.value as PartyRole)}
              aria-label="Party type"
              className="px-3 py-2 squircle-sm bg-white border border-[#d6e0e7] text-[13px]"
            >
              <option value="Customer">Customer</option>
              <option value="Retailer">Retailer</option>
            </select>
            <input
              type="text"
              value={editPhone}
              onChange={(e) => setEditPhone(e.target.value)}
              placeholder="Phone number"
              aria-label="Contact phone"
              className="px-3 py-2 squircle-sm bg-white border border-[#d6e0e7] text-[13px]"
            />
            <input
              type="email"
              value={editEmail}
              onChange={(e) => setEditEmail(e.target.value)}
              placeholder="Email address (optional)"
              aria-label="Contact email"
              className="px-3 py-2 squircle-sm bg-white border border-[#d6e0e7] text-[13px]"
            />
            <input
              type="text"
              value={editAddress}
              onChange={(e) => setEditAddress(e.target.value)}
              placeholder="Address"
              aria-label="Contact address"
              className="sm:col-span-2 px-3 py-2 squircle-sm bg-white border border-[#d6e0e7] text-[13px]"
            />
            <input
              type="text"
              value={editNote}
              onChange={(e) => setEditNote(e.target.value)}
              placeholder="Notes"
              aria-label="Contact notes"
              className="sm:col-span-2 px-3 py-2 squircle-sm bg-white border border-[#d6e0e7] text-[13px]"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setActivePanel('none')}
              className="px-3 py-1.5 squircle-sm bg-white border border-[#d6e0e7] text-[12.5px] text-[#526370] cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || editName.trim().length < 2}
              className="px-4 py-1.5 squircle-sm bg-[#101b22] text-white text-[12.5px] font-medium disabled:opacity-50 cursor-pointer"
            >
              {submitting ? 'Saving...' : 'Save Changes'}
            </button>
          </div>
        </form>
      )}

      {/* Searchable Itemized History */}
      <div className="space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <h3 className="text-[13.5px] font-semibold text-[#101b22]">
            Itemized History ({visibleHistory.length})
          </h3>
          <div className="relative w-full sm:w-[260px]">
            <Search className="w-3.5 h-3.5 text-[#7c8c98] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="search"
              aria-label="Search itemized history"
              placeholder="Search item, unit, date, or status..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-8 pr-3 py-1.5 squircle-sm bg-[#f3f6f8] border border-[#dde5ec] text-[12.5px] focus:outline-none focus:bg-white focus:border-[#101b22]"
            />
          </div>
        </div>

        {loadingDetail && visibleHistory.length === 0 ? (
          <p className="py-6 text-center text-[13px] text-[#60717d]">Loading history...</p>
        ) : visibleHistory.length > 0 ? (
          <ol className="divide-y divide-[#e6edf2] border border-[#e6edf2] squircle-md overflow-hidden">
            {visibleHistory.map((row) => (
              <li key={row.key} className="p-3.5 bg-white hover:bg-[#fafcfd] transition-colors">
                <div className="flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-mono text-[12px] text-[#60717d]">{row.date}</span>
                    <span className={`px-2 py-0.5 squircle-btn text-[11px] font-medium ${row.badgeClass}`}>
                      {row.label}
                    </span>
                  </div>
                  <span className="font-mono tabular-nums font-semibold text-[13.5px] text-[#101b22]">
                    {formatCurrency(row.totalAmount)}
                  </span>
                </div>

                {row.items.length > 0 && (
                  <ul className="mt-2 space-y-1">
                    {row.items.map((item, idx) => (
                      <li
                        key={`${row.key}-item-${idx}`}
                        className="flex items-center justify-between gap-2 text-[12.5px] text-[#2c3b46]"
                      >
                        <span>
                          <strong>{item.quantity}</strong> {item.unit ? `${item.unit} ` : '× '}
                          {item.name}
                          <span className="text-[#60717d]">
                            {' '}
                            @ {formatCurrency(item.unit_price)}
                          </span>
                        </span>
                        <span className="font-mono tabular-nums text-[#455663]">
                          {formatCurrency(item.total)}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}

                {row.notes && row.items.length === 0 && (
                  <p className="mt-1.5 text-[12.5px] text-[#526370]">{row.notes}</p>
                )}

                {row.isSale && (
                  <p className="mt-1.5 text-[11.5px] text-[#60717d]">
                    Paid {formatCurrency(row.paidAmount)}
                    {row.balanceAdded > 0 && (
                      <span className="text-[#9a4a12] font-medium">
                        {' '}
                        · Balance Due added {formatCurrency(row.balanceAdded)}
                      </span>
                    )}
                  </p>
                )}
              </li>
            ))}
          </ol>
        ) : (
          <p className="py-8 text-center text-[13px] text-[#60717d] squircle-md bg-[#f8fafb] border border-dashed border-[#d8e1e8]">
            No matching transactions for {activeParty.name} yet. Use <strong>Log Sale</strong> above to record one.
          </p>
        )}
      </div>
    </dialog>
  );
}
