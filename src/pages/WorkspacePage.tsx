import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertCircle,
  ArrowDownLeft,
  ArrowLeft,
  ArrowUpRight,
  BookOpen,
  Check,
  CheckCircle2,
  FileText,
  Loader2,
  LogOut,
  Mic,
  MicOff,
  Package,
  Pencil,
  Plus,
  Search,
  Settings,
  ShoppingBag,
  Star,
  Trash2,
  TrendingUp,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { AastraLogo } from '../components/common/AastraLogo';
import { ThemeToggle } from '../components/common/ThemeToggle';

import {
  apiAastraCancelAction,
  apiAastraChat,
  apiAastraConfirmAction,
  apiAastraDemoReset,
  apiAastraUndoAction,
  apiAastraUploadBill,
  apiAddInventoryItem,
  apiAddLedgerEntry,
  apiDeleteInventoryItem,
  apiDeleteLedgerEntry,
  apiDeleteParty,
  apiFetchWorkspace,
  apiSaveParty,
  apiUpdateInventoryItem,
  apiUpdateInventoryStock,
  apiUpdateParty,
  apiVoiceSetLanguage,
  apiVoiceSetMode,
  apiVoiceSetOwner,
  apiVoiceStart,
  apiVoiceState,
  apiVoiceStop,
  apiVoiceSubscribeEvents,
  type AastraAnalystBrief,
  type AastraBillUploadResponse,
  type AastraLiveState,
  type AastraPendingAction,
  type VoiceBackendState,
} from '../lib/apiClient';
import {
  computeAccountingTotals,
  formatCurrency,
  getLowStockItems,
  isCashInflowCategory,
  LEDGER_CATEGORIES,
  type CommandResult,
  type InventoryItem,
  type LedgerCategory,
  type LedgerEntry,
  type PartyContact,
  type PartyRole,
} from '../utils/aastraEngine';
import { BUSINESS_TYPES, type BusinessType } from '../utils/validation';
import { EASE_SMOOTH, VoiceBars } from '../components/common/MotionPrimitives';
import { PartiesTab } from '../components/workspace/PartiesTab';
import type { PageId } from '../types';

type DashTab = 'ledger' | 'parties' | 'sales' | 'purchases' | 'stock' | 'profile';

interface WorkspacePageProps {
  onSignedOut: () => void;
  onNavigate?: (page: PageId) => void;
}

const NAV_TABS: { id: DashTab; label: string; icon: typeof BookOpen }[] = [
  { id: 'ledger', label: 'Ledger', icon: BookOpen },
  { id: 'parties', label: 'Parties', icon: Users },
  { id: 'sales', label: 'Sales', icon: TrendingUp },
  { id: 'purchases', label: 'Purchases', icon: ShoppingBag },
  { id: 'stock', label: 'Stock', icon: Package },
  { id: 'profile', label: 'Profile', icon: Settings },
];

const CATEGORY_BADGE_CLASS: Record<LedgerCategory, string> = {
  Sale: 'bg-[#e8f5ee] text-[#1c5e3a]',
  'Sales Return': 'bg-[#fdf1e8] text-[#9a4a12]',
  Purchase: 'bg-[#eaf0f5] text-[#2f4b61]',
  'Purchase Return': 'bg-[#eef6d4] text-[#415308]',
  Expense: 'bg-[#f3f0f4] text-[#5c4863]',
  'Other Income': 'bg-[#e8f5ee] text-[#1c5e3a]',
};

function MiniSparkBars({ color, values }: { color: string; values: number[] }) {
  const max = Math.max(0.01, ...values.map(Math.abs));
  return (
    <span className="inline-flex items-end gap-[2px] h-4" title={`Last 7 days · ${values.map(formatCurrency).join(' / ')}`}>
      {values.map((value, i) => (
        <span
          key={i}
          className="w-[3px] rounded-full"
          style={{ height: `${16 * Math.abs(value) / max}px`, backgroundColor: value < 0 ? '#9a4a12' : color }}
        />
      ))}
    </span>
  );
}

const VOICE_WRITE_TOOLS = new Set([
  'record_ledger_entry',
  'add_inventory_item',
  'update_inventory_stock',
  'mark_party_favorite',
]);

function isBareWakePhrase(text: string): boolean {
  return /^(?:(?:(?:hey|hi|hello|ok|okay|yo|arya|हे|हेइ|हेलो|है|हैलो|हाय|हरे|हारे|अरे|अर्य|या|यी|ये|ए|ऐ|ओइ|ओए)\s*)?)(?:a?astr[ao]a?|a?asthra|a?yastraa?|austra|ostra|आस्त्रा?|अस्त्रा?|आस्ट्रा?|अस्ट्रा?|आष्ट्रा?|अष्ट्रा?|एस्त्रा?|एस्ट्रा?|एओस्ट्रा?|एओस्त्रा?|ओस्ट्रा?|ओस्त्रा?|यास्ता?|यास्तो|याँस्ता?|याँस्तो|यास्टा?|यास्टो|आष्टा(?:हरू)?|अस्टर|आस्टर)[\s,.:;!?।-]*$/i.test(
    text.trim()
  );
}

type SpeechRecInstance = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: (e: {
    resultIndex: number;
    results: ArrayLike<{ isFinal?: boolean; 0: { transcript: string } }>;
  }) => void;
  onerror: () => void;
  onend: () => void;
  start: () => void;
  stop: () => void;
};

export function WorkspacePage({ onSignedOut, onNavigate }: WorkspacePageProps) {
  const { user, profile, authReady, saveProfile, signOut } = useAuth();
  const [activeTab, setActiveTab] = useState<DashTab>('ledger');

  const [inventory, setInventory] = useState<InventoryItem[]>([]);
  const [ledger, setLedger] = useState<LedgerEntry[]>([]);
  const [parties, setParties] = useState<PartyContact[]>([]);
  const [aastraState, setAastraState] = useState<AastraLiveState | null>(null);
  const [aastraPending, setAastraPending] = useState<AastraPendingAction | null>(null);
  const [lastBillReport, setLastBillReport] = useState<AastraBillUploadResponse | null>(null);
  const [billMode, setBillMode] = useState<'purchase' | 'sale'>('purchase');
  const [unmatchedDecisions, setUnmatchedDecisions] = useState<
    Record<string, { action: 'expense_only' | 'add_to_stock'; sellingPrice: string }>
  >({});
  const [activeStripPanel, setActiveStripPanel] = useState<'none' | 'alerts' | 'loan'>('none');
  const billInputRef = useRef<HTMLInputElement | null>(null);
  const confirmCardRef = useRef<HTMLDivElement | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Filters & search
  const [searchQuery, setSearchQuery] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<'All' | LedgerCategory>('All');

  // Manual Entry Modal
  const [showAddModal, setShowAddModal] = useState(false);
  const [entryCategory, setEntryCategory] = useState<LedgerCategory>('Sale');
  const [entryDesc, setEntryDesc] = useState('');
  const [entryParty, setEntryParty] = useState('');
  const [entryItem, setEntryItem] = useState('');
  const [entryQty, setEntryQty] = useState('1');
  const [entryPayment, setEntryPayment] = useState('paid');
  const [entryPaid, setEntryPaid] = useState('');
  const [entryAmount, setEntryAmount] = useState('');
  const [entrySource, setEntrySource] = useState<LedgerEntry['source']>('Manual');

  // Stock Form (Add Item)
  const [newItemName, setNewItemName] = useState('');
  const [newItemSku, setNewItemSku] = useState('');
  const [newItemCategory, setNewItemCategory] = useState('General');
  const [newItemUnit, setNewItemUnit] = useState('packet');
  const [newItemCost, setNewItemCost] = useState('');
  const [newItemStock, setNewItemStock] = useState('');
  const [newItemReorder, setNewItemReorder] = useState('5');
  const [newItemPrice, setNewItemPrice] = useState('');
  const [newItemSupplier, setNewItemSupplier] = useState('');

  // Inline Stock Row Editor
  const [editingItemId, setEditingItemId] = useState<string | null>(null);
  const [editItemForm, setEditItemForm] = useState({
    name: '',
    sku: '',
    category: '',
    unit: '',
    unitCost: '',
    unitPrice: '',
    stock: '',
    reorderAt: '',
  });

  // Profile Form
  const [editBusinessName, setEditBusinessName] = useState('');
  const [editUsername, setEditUsername] = useState('');
  const [editOwnerName, setEditOwnerName] = useState('');
  const [editBusinessType, setEditBusinessType] = useState<BusinessType>('Retail Shop');

  // AASTRA Assistant stays ON by default; mic listening is toggled separately!
  const [aastraEnabled] = useState(true);
  const [voiceListening, setVoiceListening] = useState(false);
  const [voiceBridgeOnline, setVoiceBridgeOnline] = useState(false);
  const [voiceCloudKeySet, setVoiceCloudKeySet] = useState<boolean | null>(null);
  const [voiceLang, setVoiceLang] = useState<'en' | 'ne'>('en');
  const [voiceMode, setVoiceMode] = useState<'cloud' | 'local'>('cloud');
  const [voiceStatus, setVoiceStatus] = useState<string>('');
  const [aastraThinking, setAastraThinking] = useState(false);
  const [railError, setRailError] = useState<string | null>(null);
  const [railMessages, setRailMessages] = useState<
    Array<{
      id: string;
      role: 'user' | 'assistant' | 'error';
      text: string;
      undoActionId?: number;
      undoLedgerId?: string;
      undone?: boolean;
      analysis?: AastraAnalystBrief | null;
    }>
  >([]);
  const [commandInput, setCommandInput] = useState('');
  const [scopedParty, setScopedParty] = useState<PartyContact | null>(null);
  const [workspaceRefreshTick, setWorkspaceRefreshTick] = useState(0);
  const commandInputRef = useRef<HTMLInputElement | null>(null);
  const [liveTranscript, setLiveTranscript] = useState('');
  const [lastHeard, setLastHeard] = useState<string | null>(null);
  const [commandResult, setCommandResult] = useState<CommandResult | null>(null);
  const recognitionRef = useRef<SpeechRecInstance | null>(null);
  const voiceBridgeOnlineRef = useRef(false);
  const voiceAwakeRef = useRef(false);
  const pendingVoiceUndoLedgerIdRef = useRef<string | undefined>(undefined);
  const loadAllRef = useRef<(silent?: boolean) => void>(() => {});

  const appendRailMessage = useCallback(
    (
      role: 'user' | 'assistant' | 'error',
      text: string,
      undoActionId?: number,
      analysis?: AastraAnalystBrief | null,
      undoLedgerId?: string
    ) => {
      setRailMessages((prev) => [
        ...prev.slice(-11),
        {
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          role,
          text,
          ...(typeof undoActionId === 'number' ? { undoActionId, undone: false } : {}),
          ...(undoLedgerId ? { undoLedgerId, undone: false } : {}),
          ...(analysis ? { analysis } : {}),
        },
      ]);
    },
    []
  );

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [railMessages, aastraPending, aastraThinking]);

  useEffect(() => {
    if (aastraPending) {
      confirmCardRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }, [aastraPending]);

  useEffect(() => {
    if (profile) {
      setEditBusinessName(profile.businessName);
      setEditUsername(profile.username);
      setEditOwnerName(profile.ownerName);
      setEditBusinessType(profile.businessType);
    }
  }, [profile]);

  const loadVersion = useRef(0);
  const loadAll = useCallback(async (silent = false) => {
    if (!user) return;
    const version = ++loadVersion.current;
    if (!silent) setLoading(true);
    if (!silent) setError(null);
    try {
      const data = await apiFetchWorkspace();
      if (version !== loadVersion.current) return;
      setInventory(data.inventory);
      setLedger(data.ledger);
      setParties(data.parties ?? []);
      setAastraState(data.aastra ?? null);
      setWorkspaceRefreshTick((tick) => tick + 1);
    } catch (err) {
      if (version !== loadVersion.current) return;
      setAastraState(null);
      setError(err instanceof Error ? err.message : 'Could not load workspace.');
    } finally {
      if (version === loadVersion.current) setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    if (!authReady || !user || !profile) {
      setLoading(false);
      return;
    }
    void loadAll();
  }, [authReady, user, profile, loadAll]);

  useEffect(() => {
    loadAllRef.current = (silent = true) => {
      void loadAll(silent);
    };
  }, [loadAll]);

  useEffect(() => {
    if (!authReady || !user || !profile || !voiceBridgeOnline) return;
    // Share the signed-in business id with the Python voice bridge so hands-free
    // wake-word activation ("Hey Astra" / "हे आस्त्रा") can access SQLite workspace tools immediately.
    void apiVoiceSetOwner();
  }, [authReady, user, profile, voiceBridgeOnline]);

  useEffect(() => {
    let active = true;
    let unsubscribeSse: (() => void) | null = null;

    const applyVoiceState = (st: VoiceBackendState) => {
      const online = Boolean(st.backend_ready && !st.offline);
      voiceBridgeOnlineRef.current = online;
      setVoiceBridgeOnline(online);
      if (online) {
        setVoiceListening(Boolean(st.running));
        voiceAwakeRef.current = Boolean(st.awake);
        if (typeof st.cloud_key_set === 'boolean') setVoiceCloudKeySet(st.cloud_key_set);
        if (st.language === 'en' || st.language === 'ne') setVoiceLang(st.language);
        if (st.mode === 'cloud' || st.mode === 'local') setVoiceMode(st.mode);
      }
      return online;
    };

    const connectSse = () => {
      if (unsubscribeSse || !active) return;
      unsubscribeSse = apiVoiceSubscribeEvents((event) => {
        if (!active) return;
        if (event.type === 'state' && event.state) {
          applyVoiceState(event.state);
        } else if (event.type === 'language_changed') {
          if (event.language === 'en' || event.language === 'ne') {
            setVoiceLang(event.language);
          }
        } else if (event.type === 'mode_changed') {
          if (event.mode === 'cloud' || event.mode === 'local') {
            setVoiceMode(event.mode);
          }
        } else if (event.type === 'wake_word') {
          setVoiceListening(true);
          voiceAwakeRef.current = true;
          setVoiceStatus('Wake word heard');
          if (event.text) setLastHeard(event.text);
        } else if (event.type === 'status' && event.value) {
          setVoiceStatus(event.value);
          if (/wake word|listening|hearing/i.test(event.value)) {
            setVoiceListening(true);
          } else if (/waiting for/i.test(event.value)) {
            setVoiceListening(false);
          } else if (/stopped/i.test(event.value)) {
            setVoiceListening(false);
            voiceAwakeRef.current = false;
          }
        } else if (event.type === 'tool_call' && event.name) {
          if (VOICE_WRITE_TOOLS.has(event.name)) {
            const resultObj = event.result as Record<string, unknown> | undefined;
            const resultOk = !resultObj || resultObj.ok !== false;
            if (resultOk) {
              if (event.name === 'record_ledger_entry') {
                const entryObj = resultObj?.entry as { id?: unknown } | undefined;
                if (typeof entryObj?.id === 'string' && entryObj.id.startsWith('aastra-tx-')) {
                  pendingVoiceUndoLedgerIdRef.current = entryObj.id;
                }
              }
              loadAllRef.current(true);
            }
          }
        } else if (event.type === 'turn' && event.text) {
          const text = event.text.trim();
          if (!text) return;
          if (event.role === 'user') {
            if (!isBareWakePhrase(text)) {
              setLastHeard(text);
              setLiveTranscript('');
              appendRailMessage('user', text);
            }
          } else if (event.role === 'assistant') {
            const undoLedgerId = pendingVoiceUndoLedgerIdRef.current;
            pendingVoiceUndoLedgerIdRef.current = undefined;
            setCommandResult({
              intent: 'unknown',
              userPrompt: '',
              cleanedPrompt: '',
              assistantReply: text,
              spokenText: text,
              pendingAction: null,
              wakeWordDetected: voiceAwakeRef.current,
              dataHighlight: null,
            });
            appendRailMessage('assistant', text, undefined, null, undoLedgerId);
          }
        } else if (event.type === 'error' && event.message) {
          setRailError(event.message);
        }
      });
    };

    const probeVoiceBridge = () => {
      void apiVoiceState().then((st) => {
        if (!active) return;
        const online = applyVoiceState(st);
        if (online) {
          connectSse();
        }
      });
    };

    probeVoiceBridge();
    const retryTimer = window.setInterval(() => {
      if (!voiceBridgeOnlineRef.current) {
        probeVoiceBridge();
      }
    }, 3500);

    return () => {
      active = false;
      window.clearInterval(retryTimer);
      unsubscribeSse?.();
      unsubscribeSse = null;
      recognitionRef.current?.stop();
    };
  }, [appendRailMessage]);

  useEffect(() => {
    const refresh = () => { if (document.visibilityState === 'visible') void loadAll(true); };
    window.addEventListener('focus', refresh);
    if (!user) return () => window.removeEventListener('focus', refresh);
    const events = new EventSource('/api/workspace/events');
    let pending: number;
    events.onmessage = () => {
      window.clearTimeout(pending);
      const version = loadVersion.current;
      pending = window.setTimeout(() => { if (version === loadVersion.current) refresh(); }, 180);
    };
    const timer = window.setInterval(() => {
      if (events.readyState !== EventSource.OPEN) refresh();
    }, 15000);
    return () => {
      window.removeEventListener('focus', refresh);
      window.clearInterval(timer);
      window.clearTimeout(pending);
      events.close();
    };
  }, [user, loadAll]);

  const totals = useMemo(() => computeAccountingTotals(ledger), [ledger]);
  const week = useMemo(() => {
    const dates = Array.from({ length: 7 }, (_, i) =>
      new Date(Date.now() - (6 - i) * 86400000).toLocaleDateString('sv-SE', { timeZone: 'Asia/Kathmandu' })
    );
    return dates.map(date => computeAccountingTotals(ledger.filter(entry => entry.date === date)));
  }, [ledger]);
  const lowStock = useMemo(() => getLowStockItems(inventory), [inventory]);

  const favoritePartyNames = useMemo(() => {
    const set = new Set<string>();
    for (const p of parties) {
      if (p.isFavorite) set.add(p.name.toLowerCase());
    }
    return set;
  }, [parties]);

  const showNotice = (text: string) => {
    setNotice(text);
    setError(null);
  };

  const speakText = (text: string) => {
    if (typeof window !== 'undefined' && 'speechSynthesis' in window && text.trim()) {
      try {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(text);
        utter.rate = 1.02;
        window.speechSynthesis.speak(utter);
      } catch {
        // Ignore browser autoplay restrictions silently
      }
    }
  };

  const runPromptThroughAastra = useCallback(
    async (prompt: string) => {
      const trimmed = prompt.trim();
      if (!trimmed || busy) return;
      if (aastraPending) {
        setRailError('Approve or cancel the current entry first.');
        return;
      }
      setLastHeard(trimmed);
      setLiveTranscript('');
      setNotice(null);
      setError(null);
      setRailError(null);
      setLastBillReport(null);
      appendRailMessage('user', trimmed);

      // Always try the live Python AASTRA Brain first so typing works even if initial health check lagged!
      setAastraThinking(true);
      setBusy(true);
      try {
        const cleanMessage = trimmed.replace(/^aastra[\s,:-]+/i, '').trim() || trimmed;
        const scopedCustomerId =
          scopedParty && scopedParty.id.startsWith('aastra-cust-')
            ? Number.parseInt(scopedParty.id.slice('aastra-cust-'.length), 10)
            : null;
        const chatRes = await apiAastraChat(
          cleanMessage,
          'web-workspace',
          scopedCustomerId !== null && Number.isFinite(scopedCustomerId) ? scopedCustomerId : null
        );
        setAastraPending(chatRes.pending_action);
        setCommandResult({
          intent: 'unknown',
          userPrompt: trimmed,
          cleanedPrompt: cleanMessage,
          assistantReply: chatRes.reply,
          spokenText: chatRes.tts_text,
          pendingAction: null,
          wakeWordDetected: /^aastra\b/i.test(trimmed),
          dataHighlight: null,
        });
        appendRailMessage(
          'assistant',
          chatRes.reply,
          chatRes.auto_executed && typeof chatRes.undo_action_id === 'number'
            ? chatRes.undo_action_id
            : undefined,
          chatRes.analysis ?? null
        );
        speakText(chatRes.tts_text);
        if (chatRes.auto_executed || !aastraState?.connected) {
          await loadAll(true);
        }
        return;
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'AASTRA Brain request failed.';
        setRailError(msg);
        setError(msg);
        appendRailMessage('error', msg);
      } finally {
        setAastraThinking(false);
        setBusy(false);
      }
    },
    [aastraState, appendRailMessage, busy, aastraPending, loadAll, scopedParty]
  );

  const handleUndoVoiceLedgerEntry = async (msgId: string, ledgerId: string) => {
    if (busy) return;
    setBusy(true);
    setAastraThinking(true);
    setError(null);
    setRailError(null);
    try {
      await apiDeleteLedgerEntry(ledgerId);
      setRailMessages((prev) =>
        prev.map((m) => (m.id === msgId ? { ...m, undone: true } : m))
      );
      const undoneMsg = 'Undid the last voice entry and restored stock and balances.';
      appendRailMessage('assistant', undoneMsg);
      showNotice(undoneMsg);
      await loadAll(true);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Could not undo voice entry.';
      setError(msg);
      setRailError(msg);
      appendRailMessage('error', msg);
    } finally {
      setAastraThinking(false);
      setBusy(false);
    }
  };

  const handleUndoAastraAction = async (msgId: string, actionId: number) => {
    if (busy) return;
    setBusy(true);
    setAastraThinking(true);
    setError(null);
    setRailError(null);
    try {
      const res = await apiAastraUndoAction(actionId);
      setRailMessages((prev) =>
        prev.map((m) => (m.id === msgId ? { ...m, undone: true } : m))
      );
      appendRailMessage('assistant', res.tts_text);
      speakText(res.tts_text);
      showNotice(res.tts_text);
      await loadAll(true);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Could not undo action.';
      setError(msg);
      setRailError(msg);
      appendRailMessage('error', msg);
    } finally {
      setAastraThinking(false);
      setBusy(false);
    }
  };

  const defaultUnmatchedDecision = (unitPrice: number) => ({
    action: 'expense_only' as const,
    sellingPrice: unitPrice > 0 ? String(Math.ceil(unitPrice * 1.2)) : '',
  });

  const handleConfirmAastraPending = async () => {
    if (!aastraPending) return;
    const isBillConfirm = aastraPending.action_type === 'record_bill' && lastBillReport !== null;
    const decisions =
      isBillConfirm && billMode === 'purchase'
        ? lastBillReport.smart_split.unmatched_items.map((item) => {
            const dec = unmatchedDecisions[item.name];
            const action = dec?.action ?? 'expense_only';
            return {
              name: item.name,
              action,
              selling_price: action === 'add_to_stock' ? Number(dec?.sellingPrice ?? 0) : undefined,
            };
          })
        : [];
    const invalidItem = decisions.find(
      (d) => d.action === 'add_to_stock' && (!d.selling_price || d.selling_price <= 0)
    );
    if (invalidItem) {
      setRailError(`Enter a selling price greater than Rs. 0 to add "${invalidItem.name}" to stock.`);
      return;
    }
    setBusy(true);
    setAastraThinking(true);
    setError(null);
    setRailError(null);
    try {
      const res = await apiAastraConfirmAction(
        aastraPending.id,
        isBillConfirm
          ? {
              bill_mode: billMode,
              ...(decisions.length > 0 ? { unmatched_decisions: decisions } : {}),
            }
          : undefined
      );
      setAastraPending(null);
      setLastBillReport(null);
      setUnmatchedDecisions({});
      setBillMode('purchase');
      setCommandResult((prev) =>
        prev
          ? { ...prev, assistantReply: res.tts_text, spokenText: res.tts_text }
          : {
              intent: 'unknown',
              userPrompt: '',
              cleanedPrompt: '',
              assistantReply: res.tts_text,
              spokenText: res.tts_text,
              pendingAction: null,
              wakeWordDetected: false,
              dataHighlight: null,
            }
      );
      appendRailMessage('assistant', res.tts_text);
      speakText(res.tts_text);
      showNotice(res.tts_text);
      await loadAll(true);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Could not confirm action.';
      setError(msg);
      setRailError(msg);
      appendRailMessage('error', msg);
    } finally {
      setAastraThinking(false);
      setBusy(false);
    }
  };

  const handleCancelAastraPending = async () => {
    if (!aastraPending) return;
    setBusy(true);
    setError(null);
    setRailError(null);
    try {
      const res = await apiAastraCancelAction(aastraPending.id);
      setAastraPending(null);
      setLastBillReport(null);
      appendRailMessage('assistant', res.tts_text);
      showNotice(res.tts_text);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Could not cancel action.';
      setError(msg);
      setRailError(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleScanPaperBill = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || busy) return;
    if (aastraPending) { setRailError('Approve or cancel the current entry first.'); return; }
    setBusy(true);
    setAastraThinking(true);
    setError(null);
    setRailError(null);
    appendRailMessage('user', `Uploaded paper bill: ${file.name}`);
    try {
      const res = await apiAastraUploadBill(file);
      setLastBillReport(res);
      setBillMode(res.extracted.bill_type === 'sale' ? 'sale' : 'purchase');
      const initialDecisions: Record<
        string,
        { action: 'expense_only' | 'add_to_stock'; sellingPrice: string }
      > = {};
      for (const item of res.smart_split.unmatched_items) {
        initialDecisions[item.name] = defaultUnmatchedDecision(item.unit_price);
      }
      setUnmatchedDecisions(initialDecisions);
      setAastraPending(res.pending_action);
      setLastHeard(`Scanned paper bill: ${res.filename}`);
      setCommandResult({
        intent: 'scan_invoice',
        userPrompt: `Scanned paper bill: ${res.filename}`,
        cleanedPrompt: `Scanned paper bill: ${res.filename}`,
        assistantReply: res.tts_text,
        spokenText: res.tts_text,
        pendingAction: null,
        wakeWordDetected: false,
        dataHighlight: null,
      });
      appendRailMessage('assistant', res.tts_text);
      speakText(res.tts_text);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Paper bill scan failed.';
      setError(msg);
      setRailError(msg);
      appendRailMessage('error', msg);
    } finally {
      setAastraThinking(false);
      setBusy(false);
    }
  };

  const handleResetAastraDemo = async () => {
    if (!window.confirm('Replace all demo stock, ledger entries and customers with the original sample records?')) return;
    setBusy(true);
    setError(null);
    setRailError(null);
    try {
      const res = await apiAastraDemoReset();
      setAastraPending(null);
      setLastBillReport(null);
      setCommandResult(null);
      setRailMessages([]);
      showNotice(res.tts_text);
      await loadAll(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not reset demo data.');
    } finally {
      setBusy(false);
    }
  };

  const changeVoiceLanguage = (lang: 'en' | 'ne') => {
    if (lang === voiceLang) return;
    setVoiceLang(lang);
    void apiVoiceSetLanguage(lang)
      .then((st) => {
        if (st.language === 'en' || st.language === 'ne') setVoiceLang(st.language);
      })
      .catch(() => undefined);
  };

  const changeVoiceMode = (mode: 'cloud' | 'local') => {
    if (mode === voiceMode) return;
    setVoiceMode(mode);
    void apiVoiceSetMode(mode)
      .then((st) => {
        if (st.mode === 'cloud' || st.mode === 'local') setVoiceMode(st.mode);
      })
      .catch(() => undefined);
  };

  const startBrowserSpeech = () => {
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecInstance;
      webkitSpeechRecognition?: new () => SpeechRecInstance;
    };

    const Rec = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!Rec) {
      const msg =
        'Microphone speech is unavailable in this browser — type any command in the box below.';
      setRailError(msg);
      showNotice(msg);
      return;
    }

    try {
      const recognition = new Rec();
      recognition.lang = voiceLang === 'ne' ? 'ne-NP' : 'en-IN';
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.onresult = (event) => {
        let interim = '';
        let finalText = '';
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const piece = event.results[i]?.[0]?.transcript ?? '';
          if (event.results[i]?.isFinal) {
            finalText += piece;
          } else {
            interim += piece;
          }
        }
        if (interim.trim()) {
          setLiveTranscript(interim.trim());
        }
        if (finalText.trim()) {
          void runPromptThroughAastra(finalText.trim());
        }
      };
      recognition.onerror = () => {
        setVoiceListening(false);
      };
      recognition.onend = () => {
        setVoiceListening(false);
      };
      recognitionRef.current = recognition;
      recognition.start();
      setVoiceListening(true);
    } catch {
      setVoiceListening(false);
      showNotice('Allow microphone access or type any command below.');
    }
  };

  const toggleVoiceListening = () => {
    if (voiceListening) {
      setVoiceListening(false);
      setLiveTranscript('');
      recognitionRef.current?.stop();
      recognitionRef.current = null;
      void apiVoiceStop().catch(() => undefined);
      return;
    }

    setError(null);
    setRailError(null);

    void apiVoiceStart()
      .then((st) => {
        if (st.running) {
          voiceBridgeOnlineRef.current = true;
          setVoiceBridgeOnline(true);
          setVoiceListening(true);
          if (st.language === 'en' || st.language === 'ne') setVoiceLang(st.language);
          if (st.mode === 'cloud' || st.mode === 'local') setVoiceMode(st.mode);
          return;
        }
        startBrowserSpeech();
      })
      .catch(() => {
        startBrowserSpeech();
      });
  };

  const handleCommandSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!commandInput.trim() || busy || aastraThinking) return;
    if (aastraPending) { setRailError('Approve or cancel the current entry first.'); return; }
    const rawText = commandInput.trim();
    const looksLikeQuestion =
      rawText.endsWith('?') ||
      /^(?:what|how|show|list|did|has|does|when|who)\b/i.test(rawText);
    const text =
      scopedParty &&
      looksLikeQuestion &&
      !rawText.toLowerCase().includes(scopedParty.name.toLowerCase())
        ? `${rawText.replace(/\?+$/, '')} for ${scopedParty.name}?`
        : rawText;
    setCommandInput('');
    void runPromptThroughAastra(text);
  };

  const handleAskAastraForParty = (party: PartyContact) => {
    setScopedParty(party);
    setCommandInput(`What did ${party.name} buy and what is their balance due?`);
    window.setTimeout(() => {
      commandInputRef.current?.focus();
      commandInputRef.current?.select();
    }, 50);
  };

  const openManualAdd = (presetCategory: LedgerCategory = 'Sale') => {
    setEntryCategory(presetCategory);
    setEntryItem('');
    setEntryQty('1');
    setEntryPayment('paid');
    setEntryPaid('');
    setEntryDesc('');
    setEntryParty('');
    setEntryAmount('');
    setEntrySource('Manual');
    setShowAddModal(true);
    setError(null);
  };

  const selectStockLine = (id: string, qty: string) => {
    const item = inventory.find(row => row.id === id);
    setEntryItem(id);
    setEntryQty(qty);
    setEntryDesc(item?.name || '');
    const price = entryCategory.startsWith('Sale') ? item?.unitPrice : item?.unitCost;
    setEntryAmount(price ? (price * Number(qty)).toFixed(2) : '');
  };

  const handleSaveManualEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user) return;
    const amountNum = Number(entryAmount);
    if (entryDesc.trim().length < 2 || !Number.isFinite(amountNum) || amountNum <= 0) {
      setError('Enter a clear description and a positive amount.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Kathmandu' });
      const cleanParty = entryParty.trim();
      if (entryCategory === 'Sale' && entryPayment !== 'paid') {
        if (!cleanParty) { setError('Enter the customer name for Udharo.'); return; }
        if (entryPayment === 'partial' && !(Number(entryPaid) > 0 && Number(entryPaid) < amountNum)) {
          setError('Enter a payment between zero and the sale total.');
          return;
        }
      }
      const { entry: created } = await apiAddLedgerEntry({
        description: entryDesc.trim(),
        category: entryCategory,
        amount: amountNum,
        ...(entryItem ? { inventoryId: entryItem, quantity: Number(entryQty) } : {}),
        ...(entryCategory === 'Sale' ? { paymentStatus: entryPayment, paidAmount: Number(entryPaid) } : {}),
        source: entrySource,
        date: today,
        ...(cleanParty ? { partyName: cleanParty } : {}),
      });
      setShowAddModal(false);
      showNotice(`Added ${created.category} (${formatCurrency(created.amount)}).`);
      await loadAll(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save entry.');
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteLedger = async (id: string) => {
    if (!user || !window.confirm('Delete this transaction and reverse its linked stock and balance changes?')) return;
    try {
      await apiDeleteLedgerEntry(id);
      setLedger((prev) => prev.filter((row) => row.id !== id));
      await loadAll(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete entry.');
    }
  };

  const handleTogglePartyFavoriteByName = async (partyName: string, category: LedgerCategory) => {
    const existing = parties.find((p) => p.name.toLowerCase() === partyName.toLowerCase());
    try {
      if (existing) {
        const updated = await apiUpdateParty(existing.id, { isFavorite: !existing.isFavorite });
        setParties((prev) => prev.map((p) => (p.id === updated.id ? { ...p, isFavorite: updated.isFavorite } : p)));
      } else {
        const role: PartyRole =
          category === 'Purchase' || category === 'Purchase Return' ? 'Retailer' : 'Customer';
        const created = await apiSaveParty({ name: partyName, role, isFavorite: true });
        setParties((prev) => [created, ...prev]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update favorite.');
    }
  };

  const handleAddParty = async (input: {
    name: string;
    role: PartyRole;
    phone: string;
    email?: string;
    note: string;
    isFavorite: boolean;
  }) => {
    setBusy(true);
    setError(null);
    try {
      const saved = await apiSaveParty(input);
      setParties((prev) => {
        const exists = prev.some((p) => p.id === saved.id);
        return exists ? prev.map((p) => (p.id === saved.id ? saved : p)) : [saved, ...prev];
      });
      showNotice(`Saved ${saved.name} (${saved.role}).`);
      await loadAll(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save contact.');
    } finally {
      setBusy(false);
    }
  };

  const handleTogglePartyFavorite = async (party: PartyContact) => {
    try {
      const updated = await apiUpdateParty(party.id, { isFavorite: !party.isFavorite });
      setParties((prev) => prev.map((p) => (p.id === updated.id ? { ...p, isFavorite: updated.isFavorite } : p)));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update favorite.');
    }
  };

  const handleDeleteParty = async (id: string) => {
    if (!window.confirm('Remove this contact from Parties?')) return;
    try {
      await apiDeleteParty(id);
      setParties((prev) => prev.filter((p) => p.id !== id));
      await loadAll(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete contact.');
    }
  };

  const validateInventoryFields = (
    input: {
      name: string;
      sku: string;
      category: string;
      unit: string;
      stock: string;
      unitCost: string;
      unitPrice: string;
      reorderAt: string;
    },
    options: { requireSku: boolean; requirePositivePrice: boolean }
  ):
    | {
        ok: true;
        values: {
          name: string;
          sku: string;
          category: string;
          unit: string;
          stock: number;
          unitCost: number;
          unitPrice: number;
          reorderAt: number;
        };
      }
    | { ok: false; error: string } => {
    const name = input.name.trim().replace(/\s+/g, ' ');
    const sku = input.sku.trim();
    const category = input.category.trim();
    const unit = input.unit.trim();
    const stock = Number(input.stock);
    const unitCost = Number(input.unitCost);
    const unitPrice = Number(input.unitPrice);
    const reorderAt = Number(input.reorderAt);

    if (name.length < 2) {
      return { ok: false, error: 'Enter an item name (at least 2 characters).' };
    }
    if (options.requireSku && sku.length < 2) {
      return { ok: false, error: 'SKU must be at least 2 characters.' };
    }
    if (!category) {
      return { ok: false, error: 'Category cannot be blank.' };
    }
    if (!unit) {
      return { ok: false, error: 'Unit cannot be blank (e.g. packet, Gallon, piece, kg, liter).' };
    }
    if (input.stock.trim() === '' || !Number.isFinite(stock) || stock < 0) {
      return { ok: false, error: 'Quantity must be a non-negative number.' };
    }
    if (input.unitCost.trim() === '' || !Number.isFinite(unitCost) || unitCost < 0) {
      return { ok: false, error: 'Unit cost must be a non-negative number in Rs.' };
    }
    if (
      input.unitPrice.trim() === '' ||
      !Number.isFinite(unitPrice) ||
      (options.requirePositivePrice ? unitPrice <= 0 : unitPrice < 0)
    ) {
      return {
        ok: false,
        error: options.requirePositivePrice
          ? 'Enter a selling price greater than Rs. 0.'
          : 'Selling price must be a non-negative number in Rs.',
      };
    }
    if (input.reorderAt.trim() === '' || !Number.isFinite(reorderAt) || reorderAt < 0) {
      return { ok: false, error: 'Reorder threshold must be a non-negative number.' };
    }
    return {
      ok: true,
      values: { name, sku, category, unit, stock, unitCost, unitPrice, reorderAt },
    };
  };

  const handleAddInventory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user) return;
    const validation = validateInventoryFields(
      {
        name: newItemName,
        sku: newItemSku,
        category: newItemCategory,
        unit: newItemUnit,
        stock: newItemStock,
        unitCost: newItemCost,
        unitPrice: newItemPrice,
        reorderAt: newItemReorder,
      },
      { requireSku: false, requirePositivePrice: true }
    );
    if (!validation.ok) {
      setError(validation.error);
      return;
    }

    setBusy(true);
    setError(null);
    try {
      const created = await apiAddInventoryItem({
        ...validation.values,
        supplier: newItemSupplier.trim() || 'Local Supplier',
      });
      setNewItemCost('');
      setNewItemStock('');
      setNewItemName('');
      setNewItemSku('');
      setNewItemPrice('');
      setNewItemReorder('5');
      setNewItemSupplier('');
      showNotice(
        `Added "${created.name}" (${created.stock} ${created.unit || validation.values.unit}) to stock.`
      );
      await loadAll(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not add item.');
    } finally {
      setBusy(false);
    }
  };

  const startEditingInventory = (item: InventoryItem) => {
    setError(null);
    setEditingItemId(item.id);
    setEditItemForm({
      name: item.name,
      sku: item.sku,
      category: item.category || 'General',
      unit: item.unit || 'units',
      unitCost: String(item.unitCost ?? 0),
      unitPrice: String(item.unitPrice ?? 0),
      stock: String(item.stock),
      reorderAt: String(item.reorderAt),
    });
  };

  const cancelEditingInventory = () => {
    setEditingItemId(null);
    setError(null);
  };

  const handleSaveInlineInventory = async (itemId: string) => {
    if (!user || busy) return;
    const validation = validateInventoryFields(editItemForm, {
      requireSku: true,
      requirePositivePrice: false,
    });
    if (!validation.ok) {
      setError(validation.error);
      return;
    }

    setBusy(true);
    setError(null);
    try {
      const updated = await apiUpdateInventoryItem(itemId, validation.values);
      setEditingItemId(null);
      showNotice(`Saved changes to "${updated.name}".`);
      await loadAll(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update inventory item.');
    } finally {
      setBusy(false);
    }
  };

  const handleAdjustStock = async (item: InventoryItem, delta: number, price?: number) => {
    if (!user || busy) return;
    setBusy(true);
    setError(null);
    try {
      await apiUpdateInventoryStock(item.id, Math.max(0, item.stock + delta), item.stock, price);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update stock.');
    } finally {
      await loadAll(true);
      setBusy(false);
    }
  };

  const handleDeleteInventory = async (id: string) => {
    if (!user || !window.confirm('Remove this item from Stock? Historical transactions will remain.')) return;
    try {
      await apiDeleteInventoryItem(id);
      setInventory((prev) => prev.filter((row) => row.id !== id));
      await loadAll(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete item.');
    }
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await saveProfile({
        businessName: editBusinessName.trim() || 'My Business',
        username: editUsername.trim() || 'my-business',
        ownerName: editOwnerName.trim() || 'Business Owner',
        businessType: editBusinessType,
      });
      showNotice('Business profile saved.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update profile.');
    } finally {
      setBusy(false);
    }
  };

  const handleSignOutClick = async () => {
    recognitionRef.current?.stop();
    await signOut();
    onSignedOut();
  };

  // Filtered ledger rows
  const filteredLedger = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return ledger.filter((row) => {
      if (categoryFilter !== 'All' && row.category !== categoryFilter) return false;
      if (!q) return true;
      return (
        row.description.toLowerCase().includes(q) ||
        row.category.toLowerCase().includes(q) ||
        row.source.toLowerCase().includes(q) ||
        (row.partyName || '').toLowerCase().includes(q)
      );
    });
  }, [ledger, categoryFilter, searchQuery]);

  const salesEntries = useMemo(
    () => ledger.filter((r) => r.category === 'Sale' || r.category === 'Sales Return'),
    [ledger]
  );
  const purchaseEntries = useMemo(
    () =>
      ledger.filter(
        (r) =>
          r.category === 'Purchase' ||
          r.category === 'Purchase Return' ||
          r.category === 'Expense'
      ),
    [ledger]
  );

  const trackerBars = [
    { label: 'Sales', value: totals.grossSales, color: '#101b22' },
    { label: 'S. Return', value: totals.salesReturns, color: '#9a4a12' },
    { label: 'Purchases', value: totals.grossPurchases, color: '#5c7e98' },
    { label: 'P. Return', value: totals.purchaseReturns, color: '#a5cc18' },
    { label: 'Expenses', value: totals.expenses, color: '#7a8a96' },
    { label: 'Other Inc.', value: totals.otherIncome, color: '#1c5e3a' },
  ];
  const maxBarValue = Math.max(...trackerBars.map((b) => b.value), 1);

  const summaryRows = [
    { label: 'Net Sales', value: totals.netSales, color: '#101b22' },
    { label: 'Net Purchases', value: totals.netPurchases, color: '#5c7e98' },
    { label: 'Total Returns', value: totals.salesReturns + totals.purchaseReturns, color: '#9a4a12' },
    { label: 'Sales less purchases', value: totals.grossProfit, color: '#1c5e3a' },
  ];
  const maxSummary = Math.max(...summaryRows.map((r) => Math.abs(r.value)), 1);

  // Live text displayed in the voice transcript readout box
  const liveDisplayText = liveTranscript || commandInput || lastHeard || '';
  const isActivelyTypingOrSpeaking = Boolean(liveTranscript || commandInput);

  if (!authReady || loading) {
    return (
      <div className="min-h-screen bg-[#e9eef2] flex items-center justify-center p-8">
        <p className="text-[14px] text-[#4d5f6b]">Loading workspace...</p>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#e9eef2] p-3 sm:p-5 lg:p-6">
      <div className="mx-auto max-w-[1480px] flex flex-col gap-4">
        {/* Top Rounded Pill Shell Bar */}
        <header className="bg-white/90 backdrop-blur-md border border-[#dde4ea] squircle-lg px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3 shadow-[0_6px_24px_-16px_rgba(16,27,34,0.12)]">
          {/* Brand */}
          <div className="flex items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={() => onNavigate?.('home')}
              aria-label="Back to AASTRA home page"
              className="w-10 h-10 squircle-sm bg-[#f2f5f7] dark:bg-[#1c1c20] border border-[#dce4eb] dark:border-[#2a2a30] flex items-center justify-center shrink-0 cursor-pointer hover:bg-[#e8eff3] dark:hover:bg-[#26262c] transition-colors"
            >
              <AastraLogo surface="auto" height={22} alt="AASTRA" />
            </button>
            <div className="hidden sm:block leading-tight">
              <p className="font-display text-[15px] font-semibold text-[#101b22]">
                {profile?.businessName || 'AASTRA'}
              </p>
              <p className="text-[11px] text-[#60717d]">@{profile?.username || 'workspace'}</p>
            </div>
          </div>

          {/* Center Pill Tabs */}
          <nav
            aria-label="Workspace navigation"
            className="flex items-center gap-1 overflow-x-auto max-w-full"
          >
            {NAV_TABS.map(({ id, label, icon: Icon }) => {
              const active = activeTab === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => {
                    setActiveTab(id);
                    setError(null);
                  }}
                  className={`relative inline-flex items-center gap-1.5 px-3 py-2 squircle-btn text-[13px] font-medium whitespace-nowrap transition-colors cursor-pointer ${
                    active ? 'text-white' : 'text-[#526370] hover:bg-[#eef2f5] hover:text-[#101b22]'
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="workspace-nav-pill"
                      transition={{ duration: 0.22, ease: EASE_SMOOTH }}
                      className="absolute inset-0 bg-[#101b22] squircle-btn shadow-sm"
                    />
                  )}
                  <Icon className="w-3.5 h-3.5 relative z-10" />
                  <span className="relative z-10">{label}</span>
                </button>
              );
            })}
          </nav>

          {/* Right Utilities */}
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => openManualAdd('Sale')}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 squircle-btn bg-[#cdfa2e] text-[#0e1710] text-[13px] font-semibold hover:bg-[#bef015] transition-colors whitespace-nowrap cursor-pointer"
            >
              <Plus className="w-4 h-4 stroke-[2.3]" />
              Add Entry
            </button>
            <ThemeToggle />
            <button
              type="button"
              onClick={handleSignOutClick}
              aria-label="Sign out"
              title="Sign out"
              className="w-9 h-9 squircle-sm border border-[#dfe6ec] bg-white flex items-center justify-center text-[#526370] hover:text-[#101b22] hover:border-[#101b22] transition-colors cursor-pointer"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </header>

        {/* Sub-Header Title + Inline KPIs */}
        <div className="px-2 sm:px-3 py-1 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => onNavigate?.('home')}
              aria-label="Return to website"
              className="w-8 h-8 squircle-sm bg-white border border-[#dce4ea] flex items-center justify-center text-[#526370] hover:text-[#101b22] cursor-pointer"
            >
              <ArrowLeft className="w-4 h-4" />
            </button>
            <h1 className="font-display text-[28px] sm:text-[32px] font-medium tracking-[-0.03em] text-[#101b22]">
              {activeTab === 'ledger' && 'Dashboard'}
              {activeTab === 'parties' && 'Parties'}
              {activeTab === 'sales' && 'Sales Tracker'}
              {activeTab === 'purchases' && 'Purchases'}
              {activeTab === 'stock' && 'Stock'}
              {activeTab === 'profile' && 'Profile'}
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-6 sm:gap-9">
            <div className="flex items-center gap-2.5">
              <span className="font-mono tabular-nums text-[22px] font-medium text-[#101b22]">
                {formatCurrency(totals.netSales)}
              </span>
              <div className="leading-tight">
                <MiniSparkBars color="#1c5e3a" values={week.map(day => day.netSales)} />
                <p className="text-[11px] text-[#60717d]">Net Sales</p>
              </div>
            </div>
            <div className="flex items-center gap-2.5">
              <span
                className={`font-mono tabular-nums text-[22px] font-medium ${
                  totals.netCashFlow >= 0 ? 'text-[#1c5e3a]' : 'text-[#9a4a12]'
                }`}
              >
                {formatCurrency(totals.netCashFlow)}
              </span>
              <div className="leading-tight">
                <MiniSparkBars color="#101b22" values={week.map(day => day.netCashFlow)} />
                <p className="text-[11px] text-[#60717d]">Net Cash Flow</p>
              </div>
            </div>
            <div className="flex items-center gap-2.5">
              <span
                className={`font-mono tabular-nums text-[22px] font-medium ${
                  totals.estimatedProfit >= 0 ? 'text-[#1c5e3a]' : 'text-[#9a4a12]'
                }`}
              >
                {formatCurrency(totals.estimatedProfit)}
              </span>
              <div className="leading-tight">
                <MiniSparkBars color="#a5cc18" values={week.map(day => day.estimatedProfit)} />
                <p className="text-[11px] text-[#60717d]">Est. Profit</p>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button type="button" onClick={() => void loadAll(true)} disabled={busy}
              className="px-3 py-2 squircle-btn bg-white border border-[#cfd8e0] text-[13px] cursor-pointer">Refresh</button>
          </div>
        </div>

        {/* Hidden File Input for Scan Paper Bill */}
        <input
          ref={billInputRef}
          type="file"
          accept="image/*"
          onChange={handleScanPaperBill}
          className="hidden"
        />

        {/* Live AASTRA Backend Intelligence Strip (Loan-Readiness, Alerts, Bill Scanner, Reset) */}
        {aastraState?.connected && aastraState.loanReadiness && (
          <section className="bg-white border border-[#dde4ea] squircle-lg px-4 sm:px-5 py-3.5 space-y-3 shadow-[0_6px_22px_-18px_rgba(16,27,34,0.16)]">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-3 sm:gap-5">
                <span className="inline-flex items-center gap-2 px-3 py-1 squircle-btn bg-[#eff8f2] border border-[#bddac7] text-[#1c5e3a] text-[12px] font-semibold">
                  <span className="w-2 h-2 rounded-full bg-[#1c5e3a] animate-pulse" />
                  AASTRA Live
                  {aastraState.health?.llm_provider && (
                    <span className="text-[11px] font-medium text-[#1c5e3a]/80">
                      ·{' '}
                      {aastraState.health.llm_provider === 'cloud'
                        ? 'Cloud AI'
                        : aastraState.health.llm_provider === 'local'
                          ? 'Local AI'
                          : 'Offline Mode'}
                    </span>
                  )}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    setActiveStripPanel((p) => (p === 'loan' ? 'none' : 'loan'))
                  }
                  className="flex items-center gap-2 hover:opacity-85 transition-opacity cursor-pointer"
                  title="Click to inspect Loan-Readiness details"
                >
                  <span
                    className={`px-2.5 py-0.5 squircle-btn text-[12px] font-bold ${
                      aastraState.loanReadiness.tier === 'Gold'
                        ? 'bg-[#fef3c7] text-[#92400e] border border-[#f59e0b]/40'
                        : aastraState.loanReadiness.tier === 'Silver'
                          ? 'bg-[#eef2f6] text-[#334155] border border-[#cbd5e1]'
                          : 'bg-[#fdf1e8] text-[#9a4a12] border border-[#fdba74]'
                    }`}
                  >
                    {aastraState.loanReadiness.tier} Tier
                  </span>
                  <span className="text-[12.5px] text-[#526370]">
                    Hygiene{' '}
                    <strong className="font-mono text-[#101b22]">
                      {aastraState.loanReadiness.record_hygiene_score}/100
                    </strong>
                  </span>
                  <span className="text-[12.5px] text-[#526370]">
                    · Eligible Credit{' '}
                    <strong className="font-mono text-[#1c5e3a]">
                      Rs. {aastraState.loanReadiness.eligible_credit_npr.toLocaleString('en-IN')}
                    </strong>
                  </span>
                </button>
                {aastraState.alerts && (
                  <button
                    type="button"
                    onClick={() =>
                      setActiveStripPanel((p) => (p === 'alerts' ? 'none' : 'alerts'))
                    }
                    className="text-[12.5px] text-[#526370] hover:text-[#101b22] underline-offset-2 hover:underline cursor-pointer"
                  >
                    Active Alerts:{' '}
                    <strong className="font-mono text-[#9a4a12]">
                      {aastraState.alerts.summary.total_active}
                    </strong>
                  </button>
                )}
                {aastraState.customersSummary && (
                  <span className="text-[12.5px] text-[#526370]">
                    Balance Due:{' '}
                    <strong className="font-mono text-[#101b22]">
                      Rs. {aastraState.customersSummary.total_udharo_receivable_npr.toLocaleString('en-IN')}
                    </strong>
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => billInputRef.current?.click()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 squircle-btn bg-[#101b22] text-white text-[12px] font-medium hover:bg-[#1e2e3a] transition-colors cursor-pointer"
                >
                  <FileText className="w-3.5 h-3.5" />
                  Scan Paper Bill
                </button>
                {aastraState.demo && <button
                  type="button"
                  disabled={busy}
                  onClick={handleResetAastraDemo}
                  className="px-3 py-1.5 squircle-btn bg-white border border-[#cfd8e0] text-[#526370] text-[12px] font-medium hover:text-[#101b22] hover:border-[#101b22] transition-colors cursor-pointer"
                >
                  Reset Demo
                </button>}
              </div>
            </div>

            {activeStripPanel === 'alerts' && aastraState.alerts && (
              <div className="pt-3 border-t border-[#edf2f5] grid grid-cols-1 lg:grid-cols-2 gap-3 text-[12.5px]">
                <div className="space-y-1.5">
                  <p className="font-semibold text-[#101b22]">Active Alerts</p>
                  {aastraState.alerts.alerts.length === 0 ? (
                    <p className="text-[#60717d]">All clear — no active alerts.</p>
                  ) : (
                    aastraState.alerts.alerts.map((al) => (
                      <div
                        key={al.id}
                        className="px-3 py-2 squircle-sm bg-[#fdf6f2] border border-[#f2d6c9] text-[#7c3416]"
                      >
                        {al.message}
                      </div>
                    ))
                  )}
                </div>
                {aastraState.suggestions && aastraState.suggestions.suggestions.length > 0 && (
                  <div className="space-y-1.5">
                    <p className="font-semibold text-[#101b22]">Business Pulse Quick Actions</p>
                    <div className="space-y-1.5">
                      {aastraState.suggestions.suggestions.slice(0, 3).map((sug) => (
                        <button
                          key={sug.id}
                          type="button"
                          onClick={() => {
                            setActiveStripPanel('none');
                            void runPromptThroughAastra(sug.suggested_prompt);
                          }}
                          className="w-full text-left px-3 py-2 squircle-sm bg-[#f5f8fa] hover:bg-[#eaf1f5] border border-[#dfe7ee] transition-colors cursor-pointer"
                        >
                          <p className="font-medium text-[#101b22]">{sug.title}</p>
                          <p className="text-[11.5px] text-[#526370]">{sug.description}</p>
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {activeStripPanel === 'loan' && aastraState.loanReadiness && (
              <div className="pt-3 border-t border-[#edf2f5] space-y-2.5 text-[12.5px]">
                <div className="flex flex-wrap gap-4 text-[#526370]">
                  <span>
                    Revenue:{' '}
                    <strong className="font-mono text-[#101b22]">
                      Rs. {aastraState.loanReadiness.total_revenue.toLocaleString('en-IN')}
                    </strong>
                  </span>
                  <span>
                    Expenses:{' '}
                    <strong className="font-mono text-[#101b22]">
                      Rs. {aastraState.loanReadiness.total_expenses.toLocaleString('en-IN')}
                    </strong>
                  </span>
                  <span>
                    Estimated Profit:{' '}
                    <strong className="font-mono text-[#1c5e3a]">
                      Rs. {(aastraState.loanReadiness.estimated_profit ?? aastraState.loanReadiness.net_profit).toLocaleString('en-IN')}
                    </strong>
                  </span>
                  <span>
                    Receivables:{' '}
                    <strong className="font-mono text-[#9a4a12]">
                      Rs. {aastraState.loanReadiness.total_udharo_receivable.toLocaleString('en-IN')}
                    </strong>
                  </span>
                  <span>
                    Inventory Value:{' '}
                    <strong className="font-mono text-[#101b22]">
                      Rs. {aastraState.loanReadiness.inventory_asset_value.toLocaleString('en-IN')}
                    </strong>
                  </span>
                </div>
                {aastraState.loanReadiness.improvement_actions.length > 0 && (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                    {aastraState.loanReadiness.improvement_actions.slice(0, 2).map((act) => (
                      <div
                        key={act.id}
                        className="px-3 py-2 squircle-sm bg-[#f5f8fa] border border-[#dfe7ee]"
                      >
                        <p className="font-semibold text-[#101b22]">{act.title}</p>
                        <p className="text-[11.5px] text-[#526370] mt-0.5">{act.description}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </section>
        )}

        {/* Status Banners */}
        <AnimatePresence>
          {error && (
            <motion.div
              key="err-banner"
              initial={{ opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              role="alert"
              className="flex items-center gap-2.5 squircle-sm border border-[#e7c4b8] bg-[#fdf3ef] px-4 py-3 text-[13px] text-[#8d3719]"
            >
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </motion.div>
          )}
          {notice && (
            <motion.div
              key="notice-banner"
              initial={{ opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              className="flex items-center gap-2.5 squircle-sm border border-[#bddac7] bg-[#eff8f2] px-4 py-3 text-[13px] text-[#1c5e3a]"
            >
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{notice}</span>
            </motion.div>
          )}
        </AnimatePresence>

        {/* MAIN 2-COLUMN FLEX SPLIT — Right rail expands smoothly when AASTRA is enabled! */}
        <div className="flex flex-col xl:flex-row gap-4 items-start">
          {/* LEFT WORKSPACE COLUMN */}
          <div className="w-full xl:w-auto flex-1 min-w-0 flex flex-col gap-4">
            <AnimatePresence mode="wait">
              {activeTab === 'ledger' && (
                <motion.div
                  key="tab-ledger"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.2, ease: EASE_SMOOTH }}
                  className="flex flex-col gap-4 flex-1"
                >
                  <section className="bg-white border border-[#dde4ea] squircle-lg p-5 sm:p-6 shadow-[0_8px_28px_-22px_rgba(16,27,34,0.16)] flex-1 flex flex-col">
                    {/* Search + Manual Add */}
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
                      <div className="relative flex-1 max-w-sm">
                        <Search className="w-4 h-4 text-[#7c8c98] absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                        <input
                          type="search"
                          value={searchQuery}
                          onChange={(e) => setSearchQuery(e.target.value)}
                          placeholder="Search entries, parties, or source..."
                          className="w-full pl-9 pr-3 py-2 squircle-sm bg-[#f3f6f8] border border-transparent text-[13px] text-[#101b22] placeholder:text-[#7c8c98] focus:outline-none focus:bg-white focus:border-[#101b22]"
                        />
                      </div>
                      <button
                        type="button"
                        onClick={() => openManualAdd('Sale')}
                        className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 squircle-sm bg-[#101b22] text-white text-[13px] font-medium hover:bg-[#1e2e3a] transition-colors cursor-pointer"
                      >
                        <Plus className="w-4 h-4" />
                        Add manual entry
                      </button>
                    </div>

                    {/* Horizontal Category Filters */}
                    <div className="flex items-center gap-1.5 overflow-x-auto pb-3 mb-3 border-b border-[#edf2f5]">
                      {(['All', ...LEDGER_CATEGORIES] as const).map((cat) => {
                        const active = categoryFilter === cat;
                        return (
                          <button
                            key={cat}
                            type="button"
                            onClick={() => setCategoryFilter(cat)}
                            className={`px-3 py-1.5 squircle-btn text-[12px] font-medium whitespace-nowrap transition-colors cursor-pointer ${
                              active
                                ? 'bg-[#101b22] text-white'
                                : 'bg-[#f2f5f7] text-[#526370] hover:text-[#101b22]'
                            }`}
                          >
                            {cat}
                          </button>
                        );
                      })}
                    </div>

                    {/* Master Ledger Table */}
                    <div className="overflow-x-auto flex-1">
                      <table className="w-full text-left border-collapse min-w-[560px]">
                        <thead>
                          <tr className="text-[11px] uppercase tracking-[0.05em] text-[#7c8c98] border-b border-[#eef2f5]">
                            <th className="py-2.5 pr-3 font-medium">Date</th>
                            <th className="py-2.5 px-3 font-medium">Entry / Party</th>
                            <th className="py-2.5 px-3 font-medium">Category</th>
                            <th className="py-2.5 px-3 font-medium">Source</th>
                            <th className="py-2.5 px-3 font-medium text-right">Amount</th>
                            <th className="py-2.5 pl-2 w-8" />
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#f1f5f7] text-[13.5px]">
                          {filteredLedger.map((entry) => {
                            const inflow = isCashInflowCategory(entry.category);
                            const isFav = entry.partyName
                              ? favoritePartyNames.has(entry.partyName.toLowerCase())
                              : false;
                            return (
                              <tr key={entry.id} className="hover:bg-[#f8fafb] transition-colors">
                                <td className="py-3 pr-3 text-[#60717d] whitespace-nowrap">
                                  {entry.date}
                                </td>
                                <td className="py-3 px-3">
                                  <div className="flex items-center gap-2">
                                    <span className="font-medium text-[#101b22]">
                                      {entry.description}
                                    </span>
                                    {entry.partyName && (
                                      <button
                                        type="button"
                                        onClick={() =>
                                          void handleTogglePartyFavoriteByName(
                                            entry.partyName!,
                                            entry.category
                                          )
                                        }
                                        title={
                                          isFav
                                            ? `${entry.partyName} (Favorite)`
                                            : `Favorite ${entry.partyName}`
                                        }
                                        aria-label={
                                          isFav
                                            ? `Remove ${entry.partyName} from favorites`
                                            : `Favorite ${entry.partyName}`
                                        }
                                        className="inline-flex items-center gap-1 px-1.5 py-0.5 squircle-btn bg-[#f4f7f9] hover:bg-[#fef8e6] text-[11px] font-medium text-[#526370] transition-colors shrink-0 cursor-pointer"
                                      >
                                        <Star
                                          className={`w-3 h-3 ${
                                            isFav
                                              ? 'fill-[#d99207] text-[#d99207]'
                                              : 'text-[#95a3ae]'
                                          }`}
                                        />
                                        {entry.partyName}
                                      </button>
                                    )}
                                  </div>
                                </td>
                                <td className="py-3 px-3 whitespace-nowrap">
                                  <span
                                    className={`inline-block px-2.5 py-0.5 squircle-btn text-[11.5px] font-medium ${CATEGORY_BADGE_CLASS[entry.category]}`}
                                  >
                                    {entry.isPayment ? 'Payment' : entry.category}
                                  </span>
                                </td>
                                <td className="py-3 px-3 text-[12px] text-[#60717d] whitespace-nowrap">
                                  {entry.source}
                                </td>
                                <td
                                  className={`py-3 px-3 text-right font-mono tabular-nums font-medium whitespace-nowrap ${
                                    inflow ? 'text-[#1c5e3a]' : 'text-[#9a4a12]'
                                  }`}
                                >
                                  {inflow ? '+' : '−'}
                                  {formatCurrency(entry.amount)}
                                </td>
                                <td className="py-3 pl-2 text-right">
                                  <button
                                    type="button"
                                    aria-label={`Delete ${entry.description}`}
                                    onClick={() => handleDeleteLedger(entry.id)}
                                    className="p-1 text-[#95a3ae] hover:text-[#b44323] cursor-pointer"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                  </button>
                                </td>
                              </tr>
                            );
                          })}
                          {filteredLedger.length === 0 && (
                            <tr>
                              <td colSpan={6} className="py-12 text-center text-[13.5px] text-[#60717d]">
                                No entries match this view. Click <strong>Add manual entry</strong> or
                                enable <strong>AASTRA</strong> on the right to log by voice.
                              </td>
                            </tr>
                          )}
                        </tbody>
                      </table>
                    </div>
                  </section>

                  {/* Bottom Dual Tracker Row */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <section className="bg-white border border-[#dde4ea] squircle-lg p-5">
                      <div className="flex items-baseline justify-between mb-4">
                        <div>
                          <p className="text-[12px] font-medium text-[#60717d]">Category Breakdown</p>
                          <p className="font-mono tabular-nums text-[22px] font-medium text-[#101b22] mt-0.5">
                            {totals.entryCount}{' '}
                            <span className="font-sans text-[12px] font-normal text-[#60717d]">
                              entries
                            </span>
                          </p>
                        </div>
                      </div>
                      <div className="grid grid-cols-6 gap-2.5 items-end h-[112px] pt-2">
                        {trackerBars.map((bar) => {
                          const pct = (bar.value / maxBarValue) * 100;
                          return (
                            <div
                              key={bar.label}
                              className="flex flex-col items-center gap-1.5 h-full justify-end"
                            >
                              <span
                                title={`${bar.label}: ${formatCurrency(bar.value)}`}
                                className="w-full max-w-[30px] squircle-sm transition-all duration-300"
                                style={{ height: `${pct}%`, backgroundColor: bar.color }}
                              />
                              <span className="text-[10.5px] text-[#60717d] whitespace-nowrap">
                                {bar.label}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    </section>

                    <section className="bg-white border border-[#dde4ea] squircle-lg p-5">
                      <div className="flex items-baseline justify-between mb-4">
                        <div>
                          <p className="text-[12px] font-medium text-[#60717d]">Financial Trackers</p>
                          <p className="font-mono tabular-nums text-[22px] font-medium text-[#101b22] mt-0.5">
                            {formatCurrency(totals.grossProfit)}{' '}
                            <span className="font-sans text-[12px] font-normal text-[#60717d]">
                              sales less purchases
                            </span>
                          </p>
                        </div>
                      </div>
                      <div className="space-y-3">
                        {summaryRows.map((row) => {
                          const pct = (Math.abs(row.value) / maxSummary) * 100;
                          return (
                            <div key={row.label} className="space-y-1">
                              <div className="flex items-center justify-between text-[12px]">
                                <span className="text-[#526370]">{row.label}</span>
                                <span className="font-mono tabular-nums font-medium text-[#101b22]">
                                  {formatCurrency(row.value)}
                                </span>
                              </div>
                              <div className="h-2 w-full bg-[#eef2f5] rounded-full overflow-hidden">
                                <div
                                  className="h-full rounded-full transition-all duration-300"
                                  style={{ width: `${pct}%`, backgroundColor: row.color }}
                                />
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </section>
                  </div>
                </motion.div>
              )}

              {activeTab === 'parties' && (
                <motion.div
                  key="tab-parties"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.2, ease: EASE_SMOOTH }}
                  className="flex-1 flex flex-col"
                >
                  <PartiesTab
                    parties={parties}
                    inventory={inventory}
                    ledger={ledger}
                    refreshTick={workspaceRefreshTick}
                    busy={busy}
                    onAddParty={handleAddParty}
                    onToggleFavorite={handleTogglePartyFavorite}
                    onDeleteParty={handleDeleteParty}
                    onRefreshWorkspace={() => loadAll(true)}
                    onAskAastra={handleAskAastraForParty}
                  />
                </motion.div>
              )}

              {activeTab === 'sales' && (
                <motion.section
                  key="tab-sales"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.2, ease: EASE_SMOOTH }}
                  className="bg-white border border-[#dde4ea] squircle-lg p-6 space-y-6 flex-1"
                >
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div className="p-4 squircle-md bg-[#f4f7f9]">
                      <p className="text-[12px] text-[#60717d]">Gross Sales</p>
                      <p className="mt-1 font-mono tabular-nums text-[22px] font-semibold text-[#101b22]">
                        {formatCurrency(totals.grossSales)}
                      </p>
                    </div>
                    <div className="p-4 squircle-md bg-[#fdf4ee]">
                      <p className="text-[12px] text-[#9a4a12]">Sales Returns</p>
                      <p className="mt-1 font-mono tabular-nums text-[22px] font-semibold text-[#9a4a12]">
                        {formatCurrency(totals.salesReturns)}
                      </p>
                    </div>
                    <div className="p-4 squircle-md bg-[#edf7f1]">
                      <p className="text-[12px] text-[#1c5e3a]">Net Sales</p>
                      <p className="mt-1 font-mono tabular-nums text-[22px] font-semibold text-[#1c5e3a]">
                        {formatCurrency(totals.netSales)}
                      </p>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => openManualAdd('Sale')}
                      className="inline-flex items-center gap-1.5 px-4 py-2 squircle-btn bg-[#101b22] text-white text-[13px] font-medium cursor-pointer"
                    >
                      <Plus className="w-4 h-4" /> Log Sale
                    </button>
                    <button
                      type="button"
                      onClick={() => openManualAdd('Sales Return')}
                      className="inline-flex items-center gap-1.5 px-4 py-2 squircle-btn border border-[#d5dee5] bg-white text-[#9a4a12] text-[13px] font-medium cursor-pointer"
                    >
                      <Plus className="w-4 h-4" /> Log Sales Return
                    </button>
                  </div>
                  <div className="overflow-x-auto border-t border-[#eef2f5]">
                    <table className="w-full text-left min-w-[480px] text-[14px]">
                      <tbody className="divide-y divide-[#f1f5f7]">
                        {salesEntries.map((row) => (
                          <tr key={row.id}>
                            <td className="py-3 pr-3 text-[#60717d]">{row.date}</td>
                            <td className="py-3 px-3 font-medium text-[#101b22]">{row.description}</td>
                            <td className="py-3 px-3">
                              <span
                                className={`px-2.5 py-0.5 squircle-btn text-[11.5px] font-medium ${CATEGORY_BADGE_CLASS[row.category]}`}
                              >
                                {row.category}
                              </span>
                            </td>
                            <td
                              className={`py-3 pl-3 text-right font-mono tabular-nums font-medium ${
                                row.category === 'Sale' ? 'text-[#1c5e3a]' : 'text-[#9a4a12]'
                              }`}
                            >
                              {row.category === 'Sale' ? '+' : '−'}
                              {formatCurrency(row.amount)}
                            </td>
                          </tr>
                        ))}
                        {salesEntries.length === 0 && (
                          <tr>
                            <td colSpan={4} className="py-10 text-center text-[#60717d]">
                              No sales or sales returns recorded yet.
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </motion.section>
              )}

              {activeTab === 'purchases' && (
                <motion.section
                  key="tab-purchases"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.2, ease: EASE_SMOOTH }}
                  className="bg-white border border-[#dde4ea] squircle-lg p-6 space-y-6 flex-1"
                >
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div className="p-4 squircle-md bg-[#f4f7f9]">
                      <p className="text-[12px] text-[#60717d]">Gross Purchases</p>
                      <p className="mt-1 font-mono tabular-nums text-[22px] font-semibold text-[#101b22]">
                        {formatCurrency(totals.grossPurchases)}
                      </p>
                    </div>
                    <div className="p-4 squircle-md bg-[#f2f7dd]">
                      <p className="text-[12px] text-[#415308]">Purchase Returns</p>
                      <p className="mt-1 font-mono tabular-nums text-[22px] font-semibold text-[#415308]">
                        {formatCurrency(totals.purchaseReturns)}
                      </p>
                    </div>
                    <div className="p-4 squircle-md bg-[#f4f0f5]">
                      <p className="text-[12px] text-[#5c4863]">Expenses</p>
                      <p className="mt-1 font-mono tabular-nums text-[22px] font-semibold text-[#5c4863]">
                        {formatCurrency(totals.expenses)}
                      </p>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => openManualAdd('Purchase')}
                      className="inline-flex items-center gap-1.5 px-4 py-2 squircle-btn bg-[#101b22] text-white text-[13px] font-medium cursor-pointer"
                    >
                      <Plus className="w-4 h-4" /> Log Purchase
                    </button>
                    <button
                      type="button"
                      onClick={() => openManualAdd('Purchase Return')}
                      className="inline-flex items-center gap-1.5 px-4 py-2 squircle-btn border border-[#d5dee5] bg-white text-[#101b22] text-[13px] font-medium cursor-pointer"
                    >
                      <Plus className="w-4 h-4" /> Log Purchase Return
                    </button>
                    <button
                      type="button"
                      onClick={() => openManualAdd('Expense')}
                      className="inline-flex items-center gap-1.5 px-4 py-2 squircle-btn border border-[#d5dee5] bg-white text-[#5c4863] text-[13px] font-medium cursor-pointer"
                    >
                      <Plus className="w-4 h-4" /> Log Expense
                    </button>
                  </div>
                  <div className="overflow-x-auto border-t border-[#eef2f5]">
                    <table className="w-full text-left min-w-[480px] text-[14px]">
                      <tbody className="divide-y divide-[#f1f5f7]">
                        {purchaseEntries.map((row) => (
                          <tr key={row.id}>
                            <td className="py-3 pr-3 text-[#60717d]">{row.date}</td>
                            <td className="py-3 px-3 font-medium text-[#101b22]">{row.description}</td>
                            <td className="py-3 px-3">
                              <span
                                className={`px-2.5 py-0.5 squircle-btn text-[11.5px] font-medium ${CATEGORY_BADGE_CLASS[row.category]}`}
                              >
                                {row.category}
                              </span>
                            </td>
                            <td
                              className={`py-3 pl-3 text-right font-mono tabular-nums font-medium ${
                                row.category === 'Purchase Return' ? 'text-[#1c5e3a]' : 'text-[#9a4a12]'
                              }`}
                            >
                              {row.category === 'Purchase Return' ? '+' : '−'}
                              {formatCurrency(row.amount)}
                            </td>
                          </tr>
                        ))}
                        {purchaseEntries.length === 0 && (
                          <tr>
                            <td colSpan={4} className="py-10 text-center text-[#60717d]">
                              No purchases, returns, or expenses recorded yet.
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </motion.section>
              )}

              {activeTab === 'stock' && (
                <motion.section
                  key="tab-stock"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.2, ease: EASE_SMOOTH }}
                  className="bg-white border border-[#dde4ea] squircle-lg p-6 space-y-5 flex-1"
                >
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div className="p-3.5 squircle-md bg-[#f4f7f9]">
                      <p className="text-[11.5px] text-[#60717d]">Tracked Items</p>
                      <p className="mt-0.5 font-mono tabular-nums text-[20px] font-semibold text-[#101b22]">
                        {inventory.length}
                      </p>
                    </div>
                    <div className="p-3.5 squircle-md bg-[#fdf4ee]">
                      <p className="text-[11.5px] text-[#9a4a12]">Low-Stock Alerts</p>
                      <p className="mt-0.5 font-mono tabular-nums text-[20px] font-semibold text-[#9a4a12]">
                        {lowStock.length}
                      </p>
                    </div>
                    <div className="p-3.5 squircle-md bg-[#eff8f2]">
                      <p className="text-[11.5px] text-[#1c5e3a]">Inventory Asset Value</p>
                      <p className="mt-0.5 font-mono tabular-nums text-[20px] font-semibold text-[#1c5e3a]">
                        {formatCurrency(
                          inventory.reduce(
                            (sum, item) => sum + item.stock * (item.unitCost ?? 0),
                            0
                          )
                        )}
                      </p>
                    </div>
                  </div>

                  <datalist id="aastra-unit-presets">
                    <option value="packet" />
                    <option value="Gallon" />
                    <option value="piece" />
                    <option value="kg" />
                    <option value="liter" />
                    <option value="pack" />
                    <option value="box" />
                  </datalist>
                  <datalist id="aastra-category-presets">
                    <option value="Snacks & Noodles" />
                    <option value="Dairy & Confectionery" />
                    <option value="Beverages" />
                    <option value="Groceries & Essentials" />
                    <option value="General" />
                  </datalist>

                  <form
                    onSubmit={handleAddInventory}
                    className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5"
                  >
                    <input
                      type="text"
                      aria-label="New item name"
                      placeholder="Item name *"
                      value={newItemName}
                      onChange={(e) => setNewItemName(e.target.value)}
                      required
                      className="lg:col-span-2 px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
                    />
                    <input
                      type="text"
                      aria-label="New item category"
                      list="aastra-category-presets"
                      placeholder="Category *"
                      value={newItemCategory}
                      onChange={(e) => setNewItemCategory(e.target.value)}
                      required
                      className="px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
                    />
                    <input
                      type="text"
                      aria-label="New item unit"
                      list="aastra-unit-presets"
                      placeholder="Unit (packet, Gallon...) *"
                      value={newItemUnit}
                      onChange={(e) => setNewItemUnit(e.target.value)}
                      required
                      className="px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
                    />
                    <input
                      type="number"
                      aria-label="New item quantity"
                      min="0"
                      step="0.01"
                      placeholder="Quantity *"
                      value={newItemStock}
                      onChange={(e) => setNewItemStock(e.target.value)}
                      required
                      className="px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
                    />
                    <button
                      type="submit"
                      disabled={busy}
                      className="px-4 py-2 squircle-btn bg-[#101b22] text-white text-[13px] font-medium hover:bg-[#1e2e3a] cursor-pointer"
                    >
                      Add Item
                    </button>
                    <input
                      type="number"
                      aria-label="New item unit cost"
                      min="0"
                      step="0.01"
                      placeholder="Unit cost (Rs.) *"
                      value={newItemCost}
                      onChange={(e) => setNewItemCost(e.target.value)}
                      required
                      className="px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
                    />
                    <input
                      type="number"
                      aria-label="New item selling price"
                      min="0.01"
                      step="0.01"
                      placeholder="Selling price (Rs.) *"
                      value={newItemPrice}
                      onChange={(e) => setNewItemPrice(e.target.value)}
                      required
                      className="px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
                    />
                    <input
                      type="number"
                      aria-label="New item reorder threshold"
                      min="0"
                      step="0.01"
                      placeholder="Low alert at *"
                      value={newItemReorder}
                      onChange={(e) => setNewItemReorder(e.target.value)}
                      required
                      className="px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
                    />
                    <input
                      type="text"
                      aria-label="New item SKU"
                      placeholder="SKU (optional)"
                      value={newItemSku}
                      onChange={(e) => setNewItemSku(e.target.value)}
                      className="px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
                    />
                    <input
                      type="text"
                      aria-label="New item supplier"
                      placeholder="Supplier (optional)"
                      value={newItemSupplier}
                      onChange={(e) => setNewItemSupplier(e.target.value)}
                      className="lg:col-span-2 px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
                    />
                  </form>

                  <div className="overflow-x-auto border-t border-[#eef2f5]">
                    <table className="w-full text-left min-w-[680px] text-[13.5px]">
                      <thead>
                        <tr className="text-[11.5px] uppercase tracking-wide text-[#60717d] border-b border-[#eef2f5]">
                          <th className="py-2.5 pr-3 font-medium">Item &amp; Category</th>
                          <th className="py-2.5 px-3 font-medium">SKU</th>
                          <th className="py-2.5 px-3 text-right font-medium">Price / Cost</th>
                          <th className="py-2.5 px-3 text-right font-medium">Stock</th>
                          <th className="py-2.5 px-3 text-right font-medium">Status</th>
                          <th className="py-2.5 pl-2 text-right font-medium">Actions</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#f1f5f7]">
                        {inventory.map((item) => {
                          const isLow = item.stock <= item.reorderAt;
                          const isEditing = editingItemId === item.id;
                          if (isEditing) {
                            return (
                              <tr key={item.id} className="bg-[#f8fbfd]">
                                <td colSpan={6} className="p-3.5">
                                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
                                    <label className="text-[11.5px] text-[#526370]">
                                      Item Name
                                      <input
                                        type="text"
                                        value={editItemForm.name}
                                        onChange={(e) =>
                                          setEditItemForm((f) => ({ ...f, name: e.target.value }))
                                        }
                                        className="mt-1 w-full px-2.5 py-1.5 squircle-sm bg-white border border-[#cfd8e0] text-[13px] text-[#101b22]"
                                      />
                                    </label>
                                    <label className="text-[11.5px] text-[#526370]">
                                      SKU
                                      <input
                                        type="text"
                                        value={editItemForm.sku}
                                        onChange={(e) =>
                                          setEditItemForm((f) => ({ ...f, sku: e.target.value }))
                                        }
                                        className="mt-1 w-full px-2.5 py-1.5 squircle-sm bg-white border border-[#cfd8e0] font-mono text-[13px] text-[#101b22]"
                                      />
                                    </label>
                                    <label className="text-[11.5px] text-[#526370]">
                                      Category
                                      <input
                                        type="text"
                                        list="aastra-category-presets"
                                        value={editItemForm.category}
                                        onChange={(e) =>
                                          setEditItemForm((f) => ({ ...f, category: e.target.value }))
                                        }
                                        className="mt-1 w-full px-2.5 py-1.5 squircle-sm bg-white border border-[#cfd8e0] text-[13px] text-[#101b22]"
                                      />
                                    </label>
                                    <label className="text-[11.5px] text-[#526370]">
                                      Unit
                                      <input
                                        type="text"
                                        list="aastra-unit-presets"
                                        value={editItemForm.unit}
                                        onChange={(e) =>
                                          setEditItemForm((f) => ({ ...f, unit: e.target.value }))
                                        }
                                        className="mt-1 w-full px-2.5 py-1.5 squircle-sm bg-white border border-[#cfd8e0] text-[13px] text-[#101b22]"
                                      />
                                    </label>
                                    <label className="text-[11.5px] text-[#526370]">
                                      Unit Cost (Rs.)
                                      <input
                                        type="number"
                                        min="0"
                                        step="0.01"
                                        value={editItemForm.unitCost}
                                        onChange={(e) =>
                                          setEditItemForm((f) => ({ ...f, unitCost: e.target.value }))
                                        }
                                        className="mt-1 w-full px-2.5 py-1.5 squircle-sm bg-white border border-[#cfd8e0] font-mono text-[13px] text-[#101b22]"
                                      />
                                    </label>
                                    <label className="text-[11.5px] text-[#526370]">
                                      Selling Price (Rs.)
                                      <input
                                        type="number"
                                        min="0"
                                        step="0.01"
                                        value={editItemForm.unitPrice}
                                        onChange={(e) =>
                                          setEditItemForm((f) => ({ ...f, unitPrice: e.target.value }))
                                        }
                                        className="mt-1 w-full px-2.5 py-1.5 squircle-sm bg-white border border-[#cfd8e0] font-mono text-[13px] text-[#101b22]"
                                      />
                                    </label>
                                    <label className="text-[11.5px] text-[#526370]">
                                      Quantity
                                      <input
                                        type="number"
                                        min="0"
                                        step="0.01"
                                        value={editItemForm.stock}
                                        onChange={(e) =>
                                          setEditItemForm((f) => ({ ...f, stock: e.target.value }))
                                        }
                                        className="mt-1 w-full px-2.5 py-1.5 squircle-sm bg-white border border-[#cfd8e0] font-mono text-[13px] text-[#101b22]"
                                      />
                                    </label>
                                    <label className="text-[11.5px] text-[#526370]">
                                      Reorder Threshold
                                      <input
                                        type="number"
                                        min="0"
                                        step="0.01"
                                        value={editItemForm.reorderAt}
                                        onChange={(e) =>
                                          setEditItemForm((f) => ({ ...f, reorderAt: e.target.value }))
                                        }
                                        className="mt-1 w-full px-2.5 py-1.5 squircle-sm bg-white border border-[#cfd8e0] font-mono text-[13px] text-[#101b22]"
                                      />
                                    </label>
                                  </div>
                                  <div className="mt-3 flex items-center justify-end gap-2">
                                    <button
                                      type="button"
                                      disabled={busy}
                                      onClick={cancelEditingInventory}
                                      className="px-3 py-1.5 squircle-btn border border-[#cfd8e0] bg-white text-[12.5px] text-[#526370] hover:text-[#101b22] cursor-pointer"
                                    >
                                      Cancel
                                    </button>
                                    <button
                                      type="button"
                                      disabled={busy}
                                      onClick={() => void handleSaveInlineInventory(item.id)}
                                      className="inline-flex items-center gap-1.5 px-3.5 py-1.5 squircle-btn bg-[#cdfa2e] text-[#0e1710] text-[12.5px] font-semibold hover:bg-[#bef015] cursor-pointer"
                                    >
                                      <Check className="w-3.5 h-3.5" />
                                      Save Changes
                                    </button>
                                  </div>
                                </td>
                              </tr>
                            );
                          }
                          return (
                            <tr key={item.id}>
                              <td className="py-3.5 pr-3">
                                <div className="font-medium text-[#101b22]">{item.name}</div>
                                <div className="text-[11.5px] text-[#60717d]">
                                  {item.category || 'General'} · Alert &le; {item.reorderAt}{' '}
                                  {item.unit || 'units'}
                                </div>
                              </td>
                              <td className="py-3.5 px-3 font-mono text-[12px] text-[#60717d]">
                                {item.sku}
                              </td>
                              <td className="py-3.5 px-3 text-right font-mono tabular-nums">
                                <div className="font-medium text-[#101b22]">
                                  {item.unitPrice ? formatCurrency(item.unitPrice) : 'Set price'}
                                </div>
                                <div className="text-xs text-[#60717d]">
                                  Cost {formatCurrency(item.unitCost ?? 0)}
                                </div>
                              </td>
                              <td className="py-3.5 px-3 text-right">
                                <div className="inline-flex items-center gap-2 font-mono tabular-nums">
                                  <button
                                    type="button"
                                    aria-label={`Decrease stock for ${item.name}`}
                                    onClick={() => handleAdjustStock(item, -1)}
                                    className="w-6 h-6 squircle-sm border border-[#d5dee5] hover:bg-[#f4f7f9] cursor-pointer"
                                  >
                                    −
                                  </button>
                                  <span className="min-w-[2ch] text-center">
                                    {item.stock} {item.unit || 'units'}
                                  </span>
                                  <button
                                    type="button"
                                    aria-label={`Increase stock for ${item.name}`}
                                    onClick={() => handleAdjustStock(item, 1)}
                                    className="w-6 h-6 squircle-sm border border-[#d5dee5] hover:bg-[#f4f7f9] cursor-pointer"
                                  >
                                    +
                                  </button>
                                </div>
                              </td>
                              <td className="py-3.5 px-3 text-right text-[12px]">
                                <span
                                  className={isLow ? 'font-semibold text-[#9a4a12]' : 'text-[#60717d]'}
                                >
                                  {isLow ? 'Low stock' : 'In stock'}
                                </span>
                              </td>
                              <td className="py-3.5 pl-2 text-right">
                                <div className="inline-flex items-center gap-1">
                                  <button
                                    type="button"
                                    aria-label={`Edit ${item.name}`}
                                    onClick={() => startEditingInventory(item)}
                                    className="p-1 text-[#60717d] hover:text-[#101b22] cursor-pointer"
                                    title="Edit item inline"
                                  >
                                    <Pencil className="w-3.5 h-3.5" />
                                  </button>
                                  <button
                                    type="button"
                                    aria-label={`Delete ${item.name}`}
                                    onClick={() => handleDeleteInventory(item.id)}
                                    className="p-1 text-[#95a3ae] hover:text-[#b44323] cursor-pointer"
                                    title="Delete item"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                  </button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                        {inventory.length === 0 && (
                          <tr>
                            <td colSpan={6} className="py-10 text-center text-[#60717d]">
                              No inventory items yet. Add your first product above.
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </motion.section>
              )}

              {activeTab === 'profile' && (
                <motion.section
                  key="tab-profile"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.2, ease: EASE_SMOOTH }}
                  className="bg-white border border-[#dde4ea] squircle-lg p-6 sm:p-8 flex-1"
                >
                  <form onSubmit={handleSaveProfile} className="max-w-md space-y-4">
                    <h2 className="font-display text-[19px] font-semibold text-[#101b22]">
                      Business Account
                    </h2>
                    <div>
                      <label htmlFor="p-biz" className="block text-[13px] font-medium mb-1">
                        Business name
                      </label>
                      <input
                        id="p-biz"
                        type="text"
                        value={editBusinessName}
                        onChange={(e) => setEditBusinessName(e.target.value)}
                        className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] text-[14px]"
                      />
                    </div>
                    <div>
                      <label htmlFor="p-user" className="block text-[13px] font-medium mb-1">
                        Username
                      </label>
                      <input
                        id="p-user"
                        type="text"
                        value={editUsername}
                        onChange={(e) => setEditUsername(e.target.value)}
                        className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] text-[14px]"
                      />
                    </div>
                    <div>
                      <label htmlFor="p-owner" className="block text-[13px] font-medium mb-1">
                        Owner name
                      </label>
                      <input
                        id="p-owner"
                        type="text"
                        value={editOwnerName}
                        onChange={(e) => setEditOwnerName(e.target.value)}
                        className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] text-[14px]"
                      />
                    </div>
                    <div>
                      <label htmlFor="p-type" className="block text-[13px] font-medium mb-1">
                        Business type
                      </label>
                      <select
                        id="p-type"
                        value={editBusinessType}
                        onChange={(e) => setEditBusinessType(e.target.value as BusinessType)}
                        className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] bg-white text-[14px]"
                      >
                        {BUSINESS_TYPES.map((t) => (
                          <option key={t} value={t}>
                            {t}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="pt-2 flex items-center gap-3">
                      <button
                        type="submit"
                        disabled={busy}
                        className="px-5 py-2.5 squircle-btn bg-[#cdfa2e] text-[#0e1710] text-[13.5px] font-semibold hover:bg-[#bef015] cursor-pointer"
                      >
                        Save changes
                      </button>
                      <button
                        type="button"
                        onClick={handleSignOutClick}
                        className="px-4 py-2.5 squircle-btn border border-[#d5dee5] text-[13.5px] text-[#526370] hover:text-[#101b22] cursor-pointer"
                      >
                        Sign out
                      </button>
                    </div>
                  </form>
                </motion.section>
              )}
            </AnimatePresence>
          </div>

          {/* RIGHT ATMOSPHERIC AASTRA RAIL — Always ON by default! */}
          <motion.aside
            layout
            data-aastra-state="enabled"
            transition={{ type: 'spring', stiffness: 260, damping: 26 }}
            className="aastra-rail-gradient text-white squircle-lg p-6 xl:p-7 flex flex-col gap-4 shadow-[0_26px_64px_-22px_rgba(205,250,46,0.22)] ring-2 ring-[#cdfa2e]/45 shrink-0 w-full xl:w-[440px] xl:sticky xl:top-5 xl:self-start"
          >
            {/* Rail Header */}
            <div className="flex items-center justify-between">
              <span className="font-display text-[15px] font-semibold tracking-[-0.01em]">
                AASTRA Voice &amp; AI
              </span>
              <span className="inline-flex items-center gap-2 text-[12px] text-white/85">
                <span
                  className={`w-2 h-2 rounded-full transition-colors ${
                    aastraThinking
                      ? 'bg-[#cdfa2e] animate-ping'
                      : voiceListening || aastraState?.connected
                        ? 'bg-[#cdfa2e] animate-pulse'
                        : 'bg-amber-300'
                  }`}
                />
                {aastraThinking
                  ? 'Thinking...'
                  : voiceListening
                    ? 'Listening live'
                    : voiceBridgeOnline
                      ? 'Voice ready'
                      : aastraState?.connected
                        ? 'Ready'
                        : 'Offline fallback'}
              </span>
            </div>

            {/* Voice Language & Mode Controls */}
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div className="inline-flex rounded-full bg-white/10 p-0.5 border border-white/15">
                <button
                  type="button"
                  onClick={() => changeVoiceLanguage('en')}
                  aria-pressed={voiceLang === 'en'}
                  className={`px-3 py-1 rounded-full text-[11.5px] font-semibold transition-colors cursor-pointer ${
                    voiceLang === 'en'
                      ? 'bg-[#cdfa2e] text-[#0e1710]'
                      : 'text-white/75 hover:text-white'
                  }`}
                >
                  English
                </button>
                <button
                  type="button"
                  onClick={() => changeVoiceLanguage('ne')}
                  aria-pressed={voiceLang === 'ne'}
                  className={`px-3 py-1 rounded-full text-[11.5px] font-semibold transition-colors cursor-pointer ${
                    voiceLang === 'ne'
                      ? 'bg-[#cdfa2e] text-[#0e1710]'
                      : 'text-white/75 hover:text-white'
                  }`}
                >
                  नेपाली
                </button>
              </div>

              {voiceBridgeOnline && (
                <div className="inline-flex rounded-full bg-white/10 p-0.5 border border-white/15">
                  <button
                    type="button"
                    onClick={() => changeVoiceMode('cloud')}
                    aria-pressed={voiceMode === 'cloud'}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-semibold transition-colors cursor-pointer ${
                      voiceMode === 'cloud'
                        ? 'bg-white text-[#0e1710]'
                        : 'text-white/70 hover:text-white'
                    }`}
                  >
                    Cloud
                  </button>
                  <button
                    type="button"
                    onClick={() => changeVoiceMode('local')}
                    aria-pressed={voiceMode === 'local'}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-semibold transition-colors cursor-pointer ${
                      voiceMode === 'local'
                        ? 'bg-white text-[#0e1710]'
                        : 'text-white/70 hover:text-white'
                    }`}
                  >
                    Local
                  </button>
                </div>
              )}
            </div>

            {/* Mic Listening Toggle Button (AASTRA stays ON either way!) */}
            <div className="flex flex-col items-center text-center py-1">
              <div className="relative flex items-center justify-center">
                {voiceListening && (
                  <motion.span
                    aria-hidden="true"
                    initial={{ scale: 0.9, opacity: 0.5 }}
                    animate={{ scale: [1, 1.18, 1], opacity: [0.45, 0.08, 0.45] }}
                    transition={{ duration: 2.2, repeat: Infinity, ease: 'easeInOut' }}
                    className="absolute inset-0 squircle-xl bg-[#cdfa2e]"
                  />
                )}
                <motion.button
                  type="button"
                  whileTap={{ scale: 0.95 }}
                  onClick={toggleVoiceListening}
                  aria-pressed={voiceListening}
                  className={`relative w-[132px] h-[132px] squircle-xl flex flex-col items-center justify-center gap-2 transition-colors duration-300 cursor-pointer focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#cdfa2e]/50 ${
                    voiceListening
                      ? 'bg-[#cdfa2e] text-[#0e1710] shadow-[0_18px_46px_-10px_rgba(205,250,46,0.5)]'
                      : 'bg-[#cdfa2e]/90 text-[#0e1710] hover:bg-[#cdfa2e] shadow-[0_14px_36px_-12px_rgba(205,250,46,0.4)]'
                  }`}
                >
                  {voiceListening ? (
                    <>
                      <Mic className="w-9 h-9 stroke-[2.2]" />
                      <span className="font-display text-[12.5px] font-bold tracking-[-0.01em]">
                        Listening...
                      </span>
                    </>
                  ) : (
                    <>
                      <MicOff className="w-8 h-8 stroke-[2]" />
                      <span className="font-display text-[12.5px] font-bold tracking-[-0.01em]">
                        AASTRA ON
                      </span>
                      <span className="text-[10.5px] font-medium opacity-75">Tap for Mic</span>
                    </>
                  )}
                </motion.button>
              </div>

              <div className="mt-3 h-5 flex items-center justify-center">
                <VoiceBars active={voiceListening || aastraThinking} dark={true} />
              </div>

              <p className="mt-1.5 text-[11.5px] text-white/70">
                {voiceStatus
                  ? voiceStatus
                  : voiceBridgeOnline
                    ? voiceMode === 'cloud' && voiceCloudKeySet === false
                      ? 'Add DEEPGRAM_API_KEY in backend/.env to enable Deepgram Cloud'
                      : 'Deepgram Voice ready · Say “Hey Astra” / “हे आस्त्रा” or tap mic'
                    : 'Tap mic or type below · auto-saves with 1-click Undo'}
              </p>

              {/* LIVE CONVERSATION / TRANSCRIPT PANEL */}
              <div className="mt-3 w-full text-left">
                <div className="squircle-md bg-white/[0.11] border border-white/18 p-3.5 backdrop-blur-sm space-y-2.5 max-h-[240px] overflow-y-auto">
                  <div className="flex items-center justify-between text-[11px] uppercase tracking-[0.06em] text-white/65">
                    <span>
                      {isActivelyTypingOrSpeaking
                        ? 'Hearing / typing live'
                        : railMessages.length > 0
                          ? 'Conversation'
                          : 'Ready for commands'}
                    </span>
                    {commandResult?.wakeWordDetected && !isActivelyTypingOrSpeaking && (
                      <span className="text-[#cdfa2e] font-semibold">Wake word heard</span>
                    )}
                  </div>

                  {railMessages.length === 0 && !liveDisplayText && (
                    <p className="text-[13px] leading-[1.45] text-white/65">
                      Type anything below — log a sale, update stock, record a payment, or scan a
                      paper bill.
                    </p>
                  )}

                  {railMessages.map((msg) => (
                    <div
                      key={msg.id}
                      className={`text-[13px] leading-[1.45] px-2.5 py-2 squircle-sm ${
                        msg.role === 'user'
                          ? 'bg-white/12 text-white font-medium'
                          : msg.role === 'error'
                            ? 'bg-red-500/25 border border-red-300/40 text-red-100'
                            : 'bg-[#cdfa2e]/14 border border-[#cdfa2e]/25 text-white/95'
                      }`}
                    >
                      <span className="block text-[10px] uppercase tracking-wider opacity-65 mb-0.5">
                        {msg.role === 'user'
                          ? 'You'
                          : msg.role === 'error'
                            ? 'Notice'
                            : msg.analysis
                              ? `AASTRA · ${msg.analysis.title}`
                              : 'AASTRA'}
                      </span>
                      {msg.analysis ? (
                        <div className="space-y-2.5 mt-1">
                          <p className="text-[12.5px] leading-[1.45] text-white font-medium">
                            {msg.analysis.headline}
                          </p>
                          {msg.analysis.metrics.length > 0 && (
                            <div className="grid grid-cols-2 gap-1.5">
                              {msg.analysis.metrics.map((metric, mIdx) => (
                                <div
                                  key={`${msg.id}-m-${mIdx}`}
                                  className="rounded-lg bg-black/30 border border-white/10 px-2 py-1.5"
                                >
                                  <span className="block text-[9.5px] uppercase tracking-wider text-white/55">
                                    {metric.label}
                                  </span>
                                  <span
                                    className={`block text-[13px] font-semibold tabular-nums mt-0.5 ${
                                      metric.tone === 'positive'
                                        ? 'text-[#cdfa2e]'
                                        : metric.tone === 'danger'
                                          ? 'text-rose-300'
                                          : metric.tone === 'warning'
                                            ? 'text-amber-300'
                                            : 'text-white'
                                    }`}
                                  >
                                    {metric.value}
                                  </span>
                                  {metric.subtext && (
                                    <span className="block text-[10px] text-white/65 leading-tight mt-0.5">
                                      {metric.subtext}
                                    </span>
                                  )}
                                </div>
                              ))}
                            </div>
                          )}
                          {msg.analysis.insights.length > 0 && (
                            <div className="space-y-1.5">
                              {msg.analysis.insights.map((card, cIdx) => {
                                const badgeClass =
                                  card.priority === 'critical'
                                    ? 'bg-rose-500/25 text-rose-200 border-rose-400/40'
                                    : card.priority === 'high'
                                      ? 'bg-amber-500/25 text-amber-200 border-amber-400/40'
                                      : card.priority === 'opportunity'
                                        ? 'bg-[#cdfa2e]/20 text-[#cdfa2e] border-[#cdfa2e]/40'
                                        : 'bg-sky-500/20 text-sky-200 border-sky-400/35';
                                return (
                                  <div
                                    key={`${msg.id}-i-${cIdx}`}
                                    className="rounded-lg bg-black/25 border border-white/10 p-2 space-y-1"
                                  >
                                    <div className="flex items-center justify-between gap-2">
                                      <span
                                        className={`inline-flex items-center px-1.5 py-0.5 rounded text-[9px] font-semibold uppercase tracking-wider border ${badgeClass}`}
                                      >
                                        {card.priority}
                                      </span>
                                      <span className="text-[10.5px] font-semibold text-white/85 tabular-nums truncate">
                                        {card.impact_label}
                                      </span>
                                    </div>
                                    <p className="text-[12px] font-semibold text-white leading-snug">
                                      {card.title}
                                    </p>
                                    <p className="text-[11px] text-white/75 leading-[1.4]">
                                      {card.detail}
                                    </p>
                                    <p className="text-[11px] text-[#e7f8a8] leading-[1.4]">
                                      <span className="font-semibold">Next step:</span>{' '}
                                      {card.recommendation}
                                    </p>
                                    {card.suggested_prompt && (
                                      <button
                                        type="button"
                                        disabled={busy}
                                        onClick={() => void runPromptThroughAastra(card.suggested_prompt)}
                                        className="mt-1 inline-flex items-center gap-1 px-2 py-1 rounded-md bg-white/10 hover:bg-[#cdfa2e] hover:text-[#090d10] text-[10.5px] font-medium text-white/90 transition cursor-pointer disabled:opacity-45"
                                      >
                                        <span>{card.suggested_prompt}</span>
                                        <span aria-hidden="true">→</span>
                                      </button>
                                    )}
                                  </div>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      ) : (
                        msg.text
                      )}
                      {msg.role === 'assistant' &&
                        (typeof msg.undoActionId === 'number' || Boolean(msg.undoLedgerId)) && (
                          <div className="mt-2 flex items-center justify-between gap-2">
                            <span className="text-[10.5px] text-white/60">
                              {msg.undone ? 'Reverted' : 'Auto-saved live'}
                            </span>
                            <button
                              type="button"
                              disabled={busy || msg.undone}
                              onClick={() => {
                                if (typeof msg.undoActionId === 'number') {
                                  void handleUndoAastraAction(msg.id, msg.undoActionId);
                                } else if (msg.undoLedgerId) {
                                  void handleUndoVoiceLedgerEntry(msg.id, msg.undoLedgerId);
                                }
                              }}
                              className={`px-2.5 py-1 squircle-sm text-[11.5px] font-semibold transition cursor-pointer ${
                                msg.undone
                                  ? 'bg-white/10 text-white/40 cursor-not-allowed'
                                  : 'bg-[#cdfa2e] text-[#090d10] hover:bg-[#d8ff4a]'
                              }`}
                            >
                              {msg.undone ? 'Undone' : 'Undo'}
                            </button>
                          </div>
                        )}
                    </div>
                  ))}

                  {isActivelyTypingOrSpeaking && (
                    <p aria-live="polite" className="text-[13px] text-white/90 italic">
                      &ldquo;{liveTranscript || commandInput}&rdquo;
                      <span
                        aria-hidden="true"
                        className="inline-block w-[2px] h-3.5 bg-[#cdfa2e] ml-1 align-middle animate-pulse"
                      />
                    </p>
                  )}

                  {aastraThinking && (
                    <p className="inline-flex items-center gap-2 text-[12.5px] text-[#cdfa2e]">
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      Working on it...
                    </p>
                  )}
                  <div ref={chatEndRef} />
                </div>
              </div>

              {railError && !railMessages.some((m) => m.text === railError) && (
                <p className="mt-2 w-full text-left text-[12.5px] text-red-200 bg-red-500/20 border border-red-300/35 px-3 py-2 squircle-sm">
                  {railError}
                </p>
              )}

              {/* Live AASTRA Backend 1-Click Pending Action Card */}
              <AnimatePresence>
                {aastraPending && (
                  <motion.div
                    ref={confirmCardRef}
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -6 }}
                    transition={{ duration: 0.2, ease: EASE_SMOOTH }}
                    className="mt-3 w-full text-left bg-white text-[#101b22] squircle-md p-4 shadow-lg space-y-3"
                  >
                    <div>
                      <span className="inline-block px-2 py-0.5 squircle-btn bg-[#eef6d4] text-[#415308] text-[10.5px] font-semibold uppercase tracking-wide mb-1">
                        1-Click Confirmation Gate
                      </span>
                      <p className="font-display text-[14.5px] font-semibold">
                        {aastraPending.summary_text}
                      </p>
                    </div>

                    {/* Structured Preview Details */}
                    <div className="text-[12px] text-[#526370] space-y-1 bg-[#f5f8fa] p-2.5 squircle-sm border border-[#e5ecf1]">
                      {'quantity_before' in aastraPending.diff_preview &&
                        'quantity_after' in aastraPending.diff_preview && (
                          <p>
                            Stock:{' '}
                            <strong className="text-[#101b22] font-mono">
                              {String(aastraPending.diff_preview.quantity_before)} →{' '}
                              {String(aastraPending.diff_preview.quantity_after)}{' '}
                              {String(aastraPending.diff_preview.unit || '')}
                            </strong>
                          </p>
                        )}
                      {'customer_udharo_before_npr' in aastraPending.diff_preview &&
                        'customer_udharo_after_npr' in aastraPending.diff_preview &&
                        Number(aastraPending.diff_preview.customer_udharo_after_npr) !==
                          Number(aastraPending.diff_preview.customer_udharo_before_npr) && (
                          <p>
                            Balance Due:{' '}
                            <strong className="text-[#9a4a12] font-mono">
                              Rs.{' '}
                              {Number(
                                aastraPending.diff_preview.customer_udharo_before_npr
                              ).toLocaleString('en-IN')}{' '}
                              → Rs.{' '}
                              {Number(
                                aastraPending.diff_preview.customer_udharo_after_npr
                              ).toLocaleString('en-IN')}
                            </strong>
                          </p>
                        )}
                      {'corrected_total_npr' in aastraPending.diff_preview && (
                        <p>
                          Verified Total:{' '}
                          <strong className="text-[#1c5e3a] font-mono">
                            Rs.{' '}
                            {Number(
                              aastraPending.diff_preview.corrected_total_npr
                            ).toLocaleString('en-IN')}
                          </strong>
                          {aastraPending.diff_preview.printed_total_npr != null &&
                            Number(aastraPending.diff_preview.printed_total_npr) !==
                              Number(aastraPending.diff_preview.corrected_total_npr) && (
                              <span className="text-[#9a4a12] ml-1.5">
                                (printed Rs.{' '}
                                {Number(
                                  aastraPending.diff_preview.printed_total_npr
                                ).toLocaleString('en-IN')}
                                )
                              </span>
                            )}
                        </p>
                      )}
                      {lastBillReport && <div className="max-h-36 overflow-auto">
                        {lastBillReport.extracted.line_items.map((line, i) =>
                          <p key={i}>{line.quantity} × {line.name} at {formatCurrency(line.unit_price)}</p>)}
                        <p>Tax {formatCurrency(lastBillReport.audit.tax)}</p>
                      </div>}
                      {lastBillReport?.audit.issues.map((issue, i) => <p className="text-red-700" key={i}>{issue.message}</p>)}
                      {aastraPending.action_type === 'log_sale' && (
                        <p>
                          Paid {formatCurrency(Number(aastraPending.diff_preview.paid_amount_npr))}
                          {Number(aastraPending.diff_preview.udharo_amount_npr) > 0
                            ? ` · Balance Due ${formatCurrency(Number(aastraPending.diff_preview.udharo_amount_npr))}`
                            : ' (Cash)'}
                        </p>
                      )}
                      {lastBillReport && (
                        <>
                          <div className="flex items-center justify-between gap-2 py-1 border-b border-[#e6ecf0]">
                            <span className="text-[11px] font-medium text-[#526370]">Bill Type:</span>
                            <div className="inline-flex rounded bg-[#f0f4f7] border border-[#d6dfe5] overflow-hidden">
                              <button
                                type="button"
                                onClick={() => setBillMode('purchase')}
                                className={`px-2 py-0.5 text-[10.5px] cursor-pointer ${
                                  billMode === 'purchase'
                                    ? 'bg-[#1c5e3a] text-white font-semibold'
                                    : 'text-[#526370] hover:text-[#101b22]'
                                }`}
                              >
                                Purchase (+Stock)
                              </button>
                              <button
                                type="button"
                                onClick={() => setBillMode('sale')}
                                className={`px-2 py-0.5 text-[10.5px] cursor-pointer ${
                                  billMode === 'sale'
                                    ? 'bg-[#101b22] text-white font-semibold'
                                    : 'text-[#526370] hover:text-[#101b22]'
                                }`}
                              >
                                Customer Sale (-Stock)
                              </button>
                            </div>
                          </div>
                          {lastBillReport.smart_split.matched_items.length > 0 && (
                            <p className={billMode === 'sale' ? 'text-[#9a4a12]' : 'text-[#1c5e3a]'}>
                              {billMode === 'sale' ? 'Deducts from stock:' : 'Restocks:'}{' '}
                              {lastBillReport.smart_split.matched_items
                                .map(
                                  (m) =>
                                    `${m.inventory_name} (${billMode === 'sale' ? '-' : '+'}${m.quantity_to_add} ${m.unit})`
                                )
                                .join(', ')}
                            </p>
                          )}
                          {billMode === 'purchase' && lastBillReport.smart_split.unmatched_items.length > 0 && (
                            <div className="space-y-1.5 pt-1 border-t border-[#e6ecf0]">
                              <div className="flex items-center justify-between gap-2">
                                <p className="text-[11px] font-medium text-[#526370]">
                                  Unmatched items ({lastBillReport.smart_split.unmatched_items.length}):
                                </p>
                                <button
                                  type="button"
                                  onClick={() => {
                                    const allAdded = lastBillReport.smart_split.unmatched_items.every(
                                      (u) => unmatchedDecisions[u.name]?.action === 'add_to_stock'
                                    );
                                    const next: Record<
                                      string,
                                      { action: 'expense_only' | 'add_to_stock'; sellingPrice: string }
                                    > = {};
                                    for (const u of lastBillReport.smart_split.unmatched_items) {
                                      const cur =
                                        unmatchedDecisions[u.name] ??
                                        defaultUnmatchedDecision(u.unit_price);
                                      next[u.name] = {
                                        ...cur,
                                        action: allAdded ? 'expense_only' : 'add_to_stock',
                                      };
                                    }
                                    setUnmatchedDecisions(next);
                                  }}
                                  className="text-[10.5px] font-semibold text-[#1c5e3a] hover:underline cursor-pointer"
                                >
                                  {lastBillReport.smart_split.unmatched_items.every(
                                    (u) => unmatchedDecisions[u.name]?.action === 'add_to_stock'
                                  )
                                    ? 'Set All Expense Only'
                                    : 'Add All to Stock'}
                                </button>
                              </div>
                              <div className="max-h-48 overflow-y-auto space-y-1.5 pr-0.5">
                              {lastBillReport.smart_split.unmatched_items.map((u) => {
                                const dec =
                                  unmatchedDecisions[u.name] ??
                                  defaultUnmatchedDecision(u.unit_price);
                                return (
                                  <div
                                    key={u.name}
                                    className="p-2 rounded bg-[#f7f9fb] border border-[#e3e9ed] space-y-1.5"
                                  >
                                    <div className="flex items-center justify-between gap-2">
                                      <span className="text-[11.5px] font-medium text-[#101b22] truncate">
                                        {u.name} (x{u.quantity})
                                      </span>
                                      <div className="inline-flex rounded bg-white border border-[#d6dfe5] overflow-hidden shrink-0">
                                        <button
                                          type="button"
                                          onClick={() =>
                                            setUnmatchedDecisions((prev) => ({
                                              ...prev,
                                              [u.name]: { ...dec, action: 'expense_only' },
                                            }))
                                          }
                                          className={`px-2 py-0.5 text-[10.5px] cursor-pointer ${
                                            dec.action === 'expense_only'
                                              ? 'bg-[#101b22] text-white font-medium'
                                              : 'text-[#526370] hover:text-[#101b22]'
                                          }`}
                                        >
                                          Expense Only
                                        </button>
                                        <button
                                          type="button"
                                          onClick={() =>
                                            setUnmatchedDecisions((prev) => ({
                                              ...prev,
                                              [u.name]: { ...dec, action: 'add_to_stock' },
                                            }))
                                          }
                                          className={`px-2 py-0.5 text-[10.5px] cursor-pointer ${
                                            dec.action === 'add_to_stock'
                                              ? 'bg-[#1c5e3a] text-white font-medium'
                                              : 'text-[#526370] hover:text-[#101b22]'
                                          }`}
                                        >
                                          Add to Stock
                                        </button>
                                      </div>
                                    </div>
                                    {dec.action === 'add_to_stock' && (
                                      <div className="flex items-center gap-2">
                                        <label className="text-[10.5px] text-[#526370] shrink-0">
                                          Selling Price (Rs.):
                                        </label>
                                        <input
                                          type="number"
                                          min="0.01"
                                          step="0.01"
                                          value={dec.sellingPrice}
                                          onChange={(e) =>
                                            setUnmatchedDecisions((prev) => ({
                                              ...prev,
                                              [u.name]: { ...dec, sellingPrice: e.target.value },
                                            }))
                                          }
                                          placeholder="e.g. 200"
                                          className="w-24 px-2 py-0.5 text-[11.5px] rounded border border-[#cfd9e0] bg-white text-[#101b22]"
                                        />
                                      </div>
                                    )}
                                  </div>
                                );
                              })}
                              </div>
                            </div>
                          )}
                        </>
                      )}
                      {Array.isArray(aastraPending.diff_preview.new_items) &&
                        aastraPending.diff_preview.new_items.length > 0 && (
                          <p className="text-[#1c5e3a]">
                            New Inventory:{' '}
                            {(
                              aastraPending.diff_preview.new_items as Array<{
                                name: string;
                                quantity: number;
                                unit: string;
                              }>
                            )
                              .slice(0, 3)
                              .map((n) => `${n.name} (${n.quantity} ${n.unit})`)
                              .join(', ')}
                          </p>
                        )}
                    </div>

                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={busy || lastBillReport?.audit.is_duplicate}
                        onClick={handleConfirmAastraPending}
                        className="flex-1 inline-flex items-center justify-center gap-1.5 py-2 px-3 squircle-sm bg-[#101b22] text-white text-[12.5px] font-medium hover:bg-[#1e2e3a] disabled:opacity-50 cursor-pointer"
                      >
                        <Check className="w-3.5 h-3.5" />
                        Approve &amp; Save
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={handleCancelAastraPending}
                        className="py-2 px-3 squircle-sm bg-[#f0f4f7] text-[#526370] text-[12.5px] hover:text-[#101b22] cursor-pointer"
                      >
                        Cancel
                      </button>
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>

            </div>

            {/* Typed Command Input + Quick Upload Buttons */}
            <form onSubmit={handleCommandSubmit} className="space-y-2.5">
              {scopedParty && (
                <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 squircle-sm bg-[#cdfa2e]/15 border border-[#cdfa2e]/40 text-[11.5px] text-[#cdfa2e]">
                  <span className="truncate">
                    Customer Space: <strong className="text-white">{scopedParty.name}</strong>
                  </span>
                  <button
                    type="button"
                    onClick={() => setScopedParty(null)}
                    aria-label="Clear customer scope"
                    className="text-white/75 hover:text-white cursor-pointer"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              )}
              <div className="flex gap-2">
                <input
                  ref={commandInputRef}
                  type="text"
                  value={commandInput}
                  onChange={(e) => setCommandInput(e.target.value)}
                  placeholder='e.g. "Nitin bought 5 packets of biscuits"'
                  aria-label="Voice command input"
                  className="flex-1 min-w-0 px-3.5 py-2.5 squircle-sm bg-white/10 border border-white/18 text-[13px] text-white placeholder:text-white/55 focus:outline-none focus:border-[#cdfa2e]"
                />
                <button
                  type="submit"
                  disabled={aastraThinking || !commandInput.trim()}
                  className="px-4 py-2.5 squircle-sm bg-[#cdfa2e] text-[#0e1710] text-[13px] font-semibold hover:bg-[#bef015] disabled:opacity-55 shrink-0 cursor-pointer"
                >
                  {aastraThinking ? '...' : 'Run'}
                </button>
              </div>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => billInputRef.current?.click()}
                    className="inline-flex items-center gap-1 px-2.5 py-1 squircle-sm bg-white/10 hover:bg-white/18 text-[11.5px] text-white/90 transition-colors cursor-pointer"
                  >
                    <FileText className="w-3 h-3 text-[#cdfa2e]" />
                    Scan Paper Bill
                  </button>
                </div>
              </div>
            </form>

            {/* Bottom Cash Summary */}
            <div className="pt-4 border-t border-white/14 grid grid-cols-2 gap-4">
              <div>
                <p className="inline-flex items-center gap-1 text-[11.5px] text-white/65">
                  <ArrowDownLeft className="w-3.5 h-3.5 text-[#cdfa2e]" />
                  Cash Inflow
                </p>
                <p className="mt-1 font-mono tabular-nums text-[19px] font-medium text-white">
                  {formatCurrency(totals.totalInflow)}
                </p>
              </div>
              <div>
                <p className="inline-flex items-center gap-1 text-[11.5px] text-white/65">
                  <ArrowUpRight className="w-3.5 h-3.5 text-white/60" />
                  Cash Outflow
                </p>
                <p className="mt-1 font-mono tabular-nums text-[19px] font-medium text-white">
                  {formatCurrency(totals.totalOutflow)}
                </p>
              </div>
              <div className="col-span-2 pt-3 border-t border-white/10 flex items-center justify-between text-[12.5px]">
                <span className="text-white/70">Low-stock alerts</span>
                <span className="font-mono font-medium text-[#cdfa2e]">{lowStock.length} items</span>
              </div>
            </div>
          </motion.aside>
        </div>
      </div>

      {/* MANUAL ENTRY MODAL */}
      <AnimatePresence>
        {showAddModal && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 bg-[#101b22]/45 backdrop-blur-xs flex items-center justify-center p-4"
            onClick={() => setShowAddModal(false)}
          >
            <motion.form
              initial={{ opacity: 0, scale: 0.96, y: 12 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.96, y: 8 }}
              transition={{ duration: 0.2, ease: EASE_SMOOTH }}
              onClick={(e) => e.stopPropagation()}
              onSubmit={handleSaveManualEntry}
              className="w-full max-w-md max-h-[94dvh] overflow-y-auto bg-white squircle-xl p-6 sm:p-7 shadow-2xl border border-[#dfe6ec] space-y-4"
            >
              <div className="flex items-center justify-between">
                <h2 className="font-display text-[20px] font-semibold text-[#101b22]">
                  Add Accounting Entry
                </h2>
                <button
                  type="button"
                  aria-label="Close modal"
                  onClick={() => setShowAddModal(false)}
                  className="p-1.5 squircle-sm text-[#60717d] hover:bg-[#f0f4f7] hover:text-[#101b22] cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div>
                <label className="block text-[12.5px] font-medium text-[#526370] mb-1.5">
                  Category
                </label>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5">
                  {LEDGER_CATEGORIES.map((cat) => (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => {setEntryCategory(cat); if (entryItem) selectStockLine('', '1');}}
                      className={`py-2 px-2 squircle-sm text-[12px] font-medium transition-colors cursor-pointer ${
                        entryCategory === cat
                          ? 'bg-[#101b22] text-white'
                          : 'bg-[#f2f5f7] text-[#526370] hover:text-[#101b22]'
                      }`}
                    >
                      {cat}
                    </button>
                  ))}
                </div>
              </div>

              {error && <p role="alert" className="text-red-700 text-sm">{error}</p>}
              {!['Other Income', 'Expense'].includes(entryCategory) && (
                <div className="flex gap-2 text-sm">
                  <select aria-label="Stock item" className="min-w-0 flex-1 border rounded-lg p-2" value={entryItem} onChange={e => selectStockLine(e.target.value, entryQty)}>
                    <option value="">Ledger only · no stock movement</option>
                    {inventory.map(i => <option key={i.id} value={i.id}>{i.name} · {i.stock} {i.unit}</option>)}
                  </select>
                  {entryItem && <input aria-label="Quantity" type="number" min="0.01" step="0.01" required className="border rounded-lg p-2 w-24" value={entryQty} onChange={e => selectStockLine(entryItem, e.target.value)} />}
                </div>
              )}
              {entryCategory === 'Sale' && <div className="flex gap-2 text-sm">
                <select aria-label="Payment status" className="border rounded-lg p-2" value={entryPayment} onChange={e => setEntryPayment(e.target.value)}>
                  <option value="paid">Paid (Cash)</option><option value="udharo">Credit / Balance Due</option><option value="partial">Partial Payment</option>
                </select>
                {entryPayment === 'partial' && <input aria-label="Paid amount" placeholder="Paid Rs." type="number" required min="0.01" step="0.01" value={entryPaid} onChange={e => setEntryPaid(e.target.value)} className="border rounded-lg p-2 min-w-0" />}
              </div>}
              <div>
                <label htmlFor="m-desc"  className="block text-[12.5px] font-medium text-[#526370] mb-1">
                  Description
                </label>
                <input
                  id="m-desc"
                  type="text"
                  value={entryDesc}
                  onChange={(e) => setEntryDesc(e.target.value)}
                  placeholder="Select a stock item above to update quantity"
                  className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] text-[14px] focus:outline-none focus:bg-white focus:border-[#101b22]"
                />
              </div>

              <div>
                <label htmlFor="m-party" className="block text-[12.5px] font-medium text-[#526370] mb-1">
                  Customer or Retailer <span className="text-[#8b99a4] font-normal">(optional)</span>
                </label>
                <input
                  id="m-party"
                  type="text"
                  value={entryParty}
                  onChange={(e) => setEntryParty(e.target.value)}
                  placeholder="e.g. Ram or Metro Traders"
                  className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] text-[14px] focus:outline-none focus:bg-white focus:border-[#101b22]"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="m-amt" className="block text-[12.5px] font-medium text-[#526370] mb-1">
                    Amount (Rs.)
                  </label>
                  <input
                    id="m-amt"
                    type="number"
                    min="0.01"
                    step="0.01"
                    value={entryAmount}
                    onChange={(e) => setEntryAmount(e.target.value)}
                    placeholder="0"
                    className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] font-mono tabular-nums text-[14px] focus:outline-none focus:bg-white focus:border-[#101b22]"
                  />
                </div>
                <div>
                  <label htmlFor="m-src" className="block text-[12.5px] font-medium text-[#526370] mb-1">
                    Source
                  </label>
                  <select
                    id="m-src"
                    value={entrySource}
                    onChange={(e) => setEntrySource(e.target.value as LedgerEntry['source'])}
                    className="w-full px-3 py-2.5 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] text-[14px] focus:outline-none focus:bg-white focus:border-[#101b22]"
                  >
                    <option value="Manual">Manual</option>
                    <option value="Voice">Voice</option>
                    <option value="Invoice OCR">Invoice OCR</option>
                  </select>
                </div>
              </div>

              <button
                type="submit"
                disabled={busy}
                className="w-full py-3 squircle-btn bg-[#cdfa2e] text-[#0e1710] text-[14px] font-semibold hover:bg-[#bef015] disabled:opacity-60 transition-colors cursor-pointer"
              >
                {busy ? 'Saving...' : `Save ${entryCategory}`}
              </button>
            </motion.form>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
