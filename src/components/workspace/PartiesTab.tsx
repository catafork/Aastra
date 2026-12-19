import { useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { Plus, Search, Star, Trash2, Users } from 'lucide-react';
import {
  formatCurrency,
  type InventoryItem,
  type LedgerEntry,
  type PartyContact,
  type PartyRole,
} from '../../utils/aastraEngine';
import { EASE_SMOOTH } from '../common/MotionPrimitives';
import { PartySpace } from './PartySpace';

interface PartiesTabProps {
  parties: PartyContact[];
  inventory: InventoryItem[];
  ledger: LedgerEntry[];
  refreshTick: number;
  busy: boolean;
  onAddParty: (input: {
    name: string;
    role: PartyRole;
    phone: string;
    email: string;
    note: string;
    isFavorite: boolean;
  }) => Promise<void>;
  onToggleFavorite: (party: PartyContact) => Promise<void>;
  onDeleteParty: (id: string) => Promise<void>;
  onRefreshWorkspace: () => Promise<void>;
  onAskAastra: (party: PartyContact) => void;
}

type PartyFilter = 'All' | 'Favourites' | 'Customer' | 'Retailer';

export function PartiesTab({
  parties,
  inventory,
  ledger,
  refreshTick,
  busy,
  onAddParty,
  onToggleFavorite,
  onDeleteParty,
  onRefreshWorkspace,
  onAskAastra,
}: PartiesTabProps) {
  const [filter, setFilter] = useState<PartyFilter>('All');
  const [selectedId, setSelectedId] = useState('');
  const selected = parties.find((p) => p.id === selectedId);
  const [query, setQuery] = useState('');

  const [name, setName] = useState('');
  const [role, setRole] = useState<PartyRole>('Customer');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [note, setNote] = useState('');
  const [markFav, setMarkFav] = useState(false);

  // Fallback ledger counts/volumes when SQLite orderCount isn't set
  const statsByParty = useMemo(() => {
    const map = new Map<string, { count: number; total: number }>();
    for (const entry of ledger) {
      const key = (entry.partyName || '').trim().toLowerCase();
      if (!key) continue;
      const prev = map.get(key) ?? { count: 0, total: 0 };
      map.set(key, {
        count: prev.count + (entry.isPayment ? 0 : 1),
        total:
          prev.total +
          (entry.isPayment
            ? 0
            : entry.category.endsWith('Return')
              ? -entry.amount
              : entry.amount),
      });
    }
    return map;
  }, [ledger]);

  const visibleParties = useMemo(() => {
    const q = query.trim().toLowerCase();
    return parties
      .filter((p) => {
        if (filter === 'Favourites' && !p.isFavorite) return false;
        if (filter === 'Customer' && p.role !== 'Customer') return false;
        if (filter === 'Retailer' && p.role !== 'Retailer') return false;
        if (!q) return true;
        return (
          p.name.toLowerCase().includes(q) ||
          p.role.toLowerCase().includes(q) ||
          p.phone.toLowerCase().includes(q) ||
          (p.email || '').toLowerCase().includes(q) ||
          p.note.toLowerCase().includes(q)
        );
      })
      .sort((a, b) => Number(b.isFavorite) - Number(a.isFavorite) || a.name.localeCompare(b.name));
  }, [parties, filter, query]);

  const favCount = parties.filter((p) => p.isFavorite).length;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (name.trim().length < 2) return;
    await onAddParty({
      name: name.trim(),
      role,
      phone: phone.trim(),
      email: email.trim(),
      note: note.trim(),
      isFavorite: markFav,
    });
    setName('');
    setPhone('');
    setEmail('');
    setNote('');
    setMarkFav(false);
  };

  return (
    <section className="bg-white border border-[#dde4ea] squircle-lg p-5 sm:p-6 space-y-5 flex-1 shadow-[0_8px_28px_-22px_rgba(16,27,34,0.16)]">
      {selected && (
        <PartySpace
          party={selected}
          inventory={inventory}
          ledger={ledger}
          refreshTick={refreshTick}
          onClose={() => setSelectedId('')}
          onRefreshWorkspace={onRefreshWorkspace}
          onAskAastra={onAskAastra}
        />
      )}

      {/* Header Row */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-[19px] font-semibold text-[#101b22] flex items-center gap-2">
            <Users className="w-5 h-5 text-[#5c7e98]" />
            Customers &amp; Retailers
          </h2>
          <p className="text-[12.5px] text-[#60717d] mt-0.5">
            Click any party to open their Customer Space — view full history, log sales, record payments, or ask AASTRA.
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 px-3 py-1.5 squircle-btn bg-[#fef8e6] text-[#946200] text-[12px] font-semibold self-start sm:self-auto">
          <Star className="w-3.5 h-3.5 fill-[#d99207] text-[#d99207]" />
          {favCount} {favCount === 1 ? 'Favourite' : 'Favourites'}
        </span>
      </div>

      {/* Add Party Form */}
      <form
        onSubmit={handleSubmit}
        className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-2.5 p-3.5 squircle-md bg-[#f5f8fa] border border-[#e6edf2]"
      >
        <input
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Name (e.g. Nitin or Himalayan Mart)"
          aria-label="Customer or retailer name"
          className="lg:col-span-3 px-3.5 py-2 squircle-sm bg-white border border-[#dfe6ec] text-[13.5px] text-[#101b22] focus:outline-none focus:border-[#101b22]"
        />
        <select
          value={role}
          onChange={(e) => setRole(e.target.value as PartyRole)}
          aria-label="Contact role"
          className="lg:col-span-2 px-3 py-2 squircle-sm bg-white border border-[#dfe6ec] text-[13.5px] text-[#101b22] focus:outline-none focus:border-[#101b22]"
        >
          <option value="Customer">Customer</option>
          <option value="Retailer">Retailer</option>
        </select>
        <input
          type="text"
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          placeholder="Phone (optional)"
          aria-label="Contact phone"
          className="lg:col-span-2 px-3 py-2 squircle-sm bg-white border border-[#dfe6ec] text-[13.5px] text-[#101b22] focus:outline-none focus:border-[#101b22]"
        />
        <input
          type="text"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Short note (optional)"
          aria-label="Short note"
          className="lg:col-span-2 px-3 py-2 squircle-sm bg-white border border-[#dfe6ec] text-[13.5px] text-[#101b22] focus:outline-none focus:border-[#101b22]"
        />
        <button
          type="button"
          onClick={() => setMarkFav((v) => !v)}
          aria-pressed={markFav}
          title="Tag as Favourite"
          className={`lg:col-span-1 inline-flex items-center justify-center py-2 px-2 squircle-sm border transition-colors cursor-pointer ${
            markFav
              ? 'bg-[#fef8e6] border-[#e7c463] text-[#946200]'
              : 'bg-white border-[#dfe6ec] text-[#7c8c98] hover:text-[#101b22]'
          }`}
        >
          <Star className={`w-4 h-4 ${markFav ? 'fill-[#d99207] text-[#d99207]' : ''}`} />
        </button>
        <button
          type="submit"
          disabled={busy || name.trim().length < 2}
          className="lg:col-span-2 inline-flex items-center justify-center gap-1.5 px-3 py-2 squircle-sm bg-[#101b22] text-white text-[13px] font-medium hover:bg-[#1e2e3a] disabled:opacity-50 cursor-pointer"
        >
          <Plus className="w-4 h-4" />
          Add
        </button>
      </form>

      {/* Filter & Search Row */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-1.5 overflow-x-auto">
          {(['All', 'Favourites', 'Customer', 'Retailer'] as const).map((tab) => {
            const active = filter === tab;
            return (
              <button
                key={tab}
                type="button"
                onClick={() => setFilter(tab)}
                className={`px-3 py-1.5 squircle-btn text-[12px] font-medium whitespace-nowrap transition-colors cursor-pointer ${
                  active
                    ? 'bg-[#101b22] text-white'
                    : 'bg-[#f2f5f7] text-[#526370] hover:text-[#101b22]'
                }`}
              >
                {tab === 'Customer' ? 'Customers' : tab === 'Retailer' ? 'Retailers' : tab}
              </button>
            );
          })}
        </div>
        <div className="relative w-full sm:w-[240px]">
          <Search className="w-3.5 h-3.5 text-[#7c8c98] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search name, phone, or note..."
            className="w-full pl-8 pr-3 py-1.5 squircle-sm bg-[#f3f6f8] text-[13px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
          />
        </div>
      </div>

      {/* Contacts Grid */}
      {visibleParties.length > 0 ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {visibleParties.map((party) => {
            const stats = statsByParty.get(party.name.toLowerCase()) ?? { count: 0, total: 0 };
            const orderCount = party.orderCount ?? stats.count;
            const totalVolume = party.totalPurchases ?? stats.total;
            const balanceDue = party.balance ?? 0;

            return (
              <motion.article
                key={party.id}
                onClick={(e) => {
                  if (!(e.target as Element).closest('button')) setSelectedId(party.id);
                }}
                layout
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.2, ease: EASE_SMOOTH }}
                className={`cursor-pointer p-4 squircle-md border flex flex-col justify-between gap-3 transition-colors hover:border-[#101b22]/30 ${
                  party.isFavorite
                    ? 'bg-[#fffdf6] border-[#ead7a1]'
                    : 'bg-[#f9fbfc] border-[#e5ecf1]'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <h3 className="font-display text-[15px] font-semibold text-[#101b22] truncate">
                        <button
                          type="button"
                          className="cursor-pointer hover:underline"
                          onClick={() => setSelectedId(party.id)}
                        >
                          {party.name}
                        </button>
                      </h3>
                      <span
                        className={`px-2 py-0.5 squircle-btn text-[11px] font-medium ${
                          party.role === 'Customer'
                            ? 'bg-[#e8f5ee] text-[#1c5e3a]'
                            : 'bg-[#eaf0f5] text-[#2f4b61]'
                        }`}
                      >
                        {party.role}
                      </span>
                      {party.isFavorite && (
                        <span className="px-2 py-0.5 squircle-btn text-[11px] font-medium bg-[#fef3cc] text-[#8a5a00]">
                          Favourite
                        </span>
                      )}
                      {balanceDue > 0 && (
                        <span className="px-2 py-0.5 squircle-btn text-[11px] font-medium bg-[#fdf1e8] text-[#9a4a12]">
                          Due {formatCurrency(balanceDue)}
                        </span>
                      )}
                    </div>
                    {(party.phone || party.note) && (
                      <p className="mt-1 text-[12.5px] text-[#60717d] truncate">
                        {[party.phone, party.note].filter(Boolean).join(' · ')}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() => void onToggleFavorite(party)}
                      aria-label={
                        party.isFavorite
                          ? `Remove ${party.name} from favourites`
                          : `Mark ${party.name} as favourite`
                      }
                      aria-pressed={party.isFavorite}
                      className="p-1.5 squircle-sm hover:bg-white transition-colors cursor-pointer"
                    >
                      <Star
                        className={`w-4 h-4 ${
                          party.isFavorite
                            ? 'fill-[#d99207] text-[#d99207]'
                            : 'text-[#95a3ae] hover:text-[#d99207]'
                        }`}
                      />
                    </button>
                    <button
                      type="button"
                      onClick={() => void onDeleteParty(party.id)}
                      aria-label={`Delete ${party.name}`}
                      className="p-1.5 squircle-sm text-[#95a3ae] hover:text-[#b44323] hover:bg-white transition-colors cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                <div className="pt-2.5 border-t border-black/5 flex items-center justify-between text-[12px]">
                  <span className="text-[#60717d]">
                    {orderCount} {orderCount === 1 ? 'order' : 'orders'}
                  </span>
                  <span className="font-mono tabular-nums font-medium text-[#101b22]">
                    {formatCurrency(totalVolume)}
                  </span>
                </div>
              </motion.article>
            );
          })}
        </div>
      ) : (
        <div className="py-12 text-center text-[13.5px] text-[#60717d] squircle-md bg-[#f8fafb] border border-dashed border-[#d8e1e8]">
          No customers or retailers match this view. Add one above or tell AASTRA{' '}
          <strong>&ldquo;Nitin bought 5 packets of biscuits&rdquo;</strong>.
        </div>
      )}
    </section>
  );
}
