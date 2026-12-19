import { useEffect, useRef, useState } from 'react';
import { formatCurrency, type PartyContact, type LedgerEntry } from '../../utils/aastraEngine';

interface Props {
  party: PartyContact;
  ledger: LedgerEntry[];
  onClose: () => void;
}

export function PartySpace({ party, ledger, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [search, setSearch] = useState('');
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);

  const history = ledger.filter(entry => entry.customerId
    ? entry.customerId === party.id
    : entry.partyName?.trim().toLowerCase() === party.name.trim().toLowerCase());
  const visible = history.filter(entry =>
    [entry.date, entry.isPayment ? 'payment' : entry.category, entry.description, entry.amount,
      ...entry.items?.map(line => line.name) ?? []].join(' ').toLowerCase().includes(search.trim().toLowerCase()));
  const supplied = history.reduce((sum, row) =>
    sum + (row.category === 'Purchase' ? row.amount : row.category === 'Purchase Return' ? -row.amount : 0), 0);

  return (
    <dialog ref={dialog} aria-labelledby="party-title" onCancel={onClose}
      className="m-auto w-[min(94vw,640px)] max-h-[85dvh] rounded-3xl p-5 sm:p-7 bg-white text-[#101b22] backdrop:bg-black/45">
      <div className="flex justify-between items-start gap-3">
        <div>
          <p className="text-xs text-[#526370]">{party.role} {party.phone}</p>
          <h2 id="party-title" className="font-display font-semibold text-xl">{party.name}</h2>
          {party.note && <p className="text-sm">{party.note}</p>}
        </div>
        <button className="rounded-full px-3 py-2 bg-[#eef2f5] text-sm cursor-pointer" onClick={onClose}>Close</button>
      </div>
      <dl className="my-4 flex flex-wrap gap-5 p-4 rounded-xl bg-[#f4f7f9] text-sm">
        {party.balance !== undefined && <>
          <div><dt>Purchased</dt><dd className="font-semibold">{formatCurrency(party.totalPurchases ?? 0)}</dd></div>
          <div><dt>Paid</dt><dd className="font-semibold">{formatCurrency(party.totalPaid ?? 0)}</dd></div>
          <div><dt>Open Udharo</dt><dd className="font-semibold">{formatCurrency(party.balance)}</dd></div>
        </>}
        {(party.role === 'Retailer' || supplied !== 0) && <div><dt>Net supplied</dt><dd>{formatCurrency(supplied)}</dd></div>}
      </dl>
      <input type="search" aria-label="Search transactions" placeholder="Search item, date or amount" className="border border-[#cfd8e0] rounded-xl px-3 py-2 w-full text-sm" value={search} onChange={e => setSearch(e.target.value)} />
      <ol className="divide-y divide-[#e1e8ed] text-sm">
        {visible.map(entry => (
          <li key={entry.id} className="py-4">
            <div className="flex gap-3 justify-between font-semibold">
              <span>{entry.date} · {entry.isPayment ? 'Udharo payment' : entry.category}</span>
              <span>{formatCurrency(entry.amount)}</span>
            </div>
            {entry.items?.map((item, i) => (
              <p key={i}>{item.quantity} × {item.name} {item.unit && '(' + item.unit + ')'} · {formatCurrency(item.unit_price)} each</p>
            ))}
            {entry.category === 'Sale' && <p className="text-xs text-[#526370] mt-1">
              Paid at sale {formatCurrency(entry.paidAmount ?? entry.amount)} · Udharo added {formatCurrency(entry.amount - (entry.paidAmount ?? entry.amount))}
            </p>}
          </li>
        ))}
      </ol>
      {!visible.length && <p className="py-6 text-sm">No transactions found.</p>}
    </dialog>
  );
}
