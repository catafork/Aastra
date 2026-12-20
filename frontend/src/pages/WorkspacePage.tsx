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
  LogOut,
  Mic,
  Package,
  Plus,
  Power,
  Search,
  Settings,
  ShoppingBag,
  Star,
  Terminal,
  Trash2,
  TrendingUp,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { AastraLogo } from '../components/common/AastraLogo';
import { ThemeToggle } from '../components/common/ThemeToggle';
import {
  apiAastraSendText,
  apiAastraSetLanguage,
  apiAastraSetOwner,
  apiAastraStart,
  apiAastraState,
  apiAastraStop,
  apiAastraSubscribeEvents,
  apiAddInventoryItem,
  apiAddLedgerEntry,
  apiDeleteInventoryItem,
  apiDeleteLedgerEntry,
  apiDeleteParty,
  apiFetchWorkspace,
  apiLoadStarterRecords,
  apiSaveParty,
  apiUpdateInventoryStock,
  apiUpdateParty,
} from '../lib/apiClient';
import {
  computeAccountingTotals,
  formatCurrency,
  getLowStockItems,
  isCashInflowCategory,
  LEDGER_CATEGORIES,
  matchVoiceIntent,
  type CommandResult,
  type InventoryItem,
  type LedgerCategory,
  type LedgerEntry,
  type PartyContact,
  type PartyRole,
  type PendingAction,
} from '../utils/aastraEngine';
import { BUSINESS_TYPES, type BusinessType } from '../utils/validation';
import { EASE_SMOOTH, VoiceBars } from '../components/common/MotionPrimitives';
import { PartiesTab } from '../components/workspace/PartiesTab';
import { CommandsTab } from '../components/workspace/CommandsTab';
import type { PageId } from '../types';

type DashTab = 'ledger' | 'parties' | 'sales' | 'purchases' | 'stock' | 'commands' | 'profile';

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
  { id: 'commands', label: 'Commands', icon: Terminal },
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

function MiniSparkBars({ color, pattern }: { color: string; pattern: number[] }) {
  return (
    <span className="inline-flex items-end gap-[2px] h-4" aria-hidden="true">
      {pattern.map((h, i) => (
        <span
          key={i}
          className="w-[3px] rounded-full"
          style={{ height: `${h}px`, backgroundColor: color, opacity: 0.45 + (i % 3) * 0.25 }}
        />
      ))}
    </span>
  );
}

const BACKEND_WRITE_TOOLS = new Set([
  'record_ledger_entry',
  'add_inventory_item',
  'update_inventory_stock',
  'mark_party_favorite',
]);

function isWakePhrase(text: string): boolean {
  return /^(?:(?:(?:hey|hi|hello|ok|okay|yo|arya|हे|हेइ|हेलो|है|हैलो|हाय|हरे|हारे|अरे|अर्य|या|यी|ये|ए|ऐ|ओइ|ओए)\s*)?)(?:a?astr[ao]a?|a?asthra|a?yastraa?|austra|ostra|आस्त्रा?|अस्त्रा?|आस्ट्रा?|अस्ट्रा?|आष्ट्रा?|अष्ट्रा?|एस्त्रा?|एस्ट्रा?|एओस्ट्रा?|एओस्त्रा?|ओस्ट्रा?|ओस्त्रा?|यास्ता?|यास्तो|याँस्ता?|याँस्तो|यास्टा?|यास्टो|आष्टा(?:हरू)?|अस्टर|आस्टर)[\s,.:;!?।-]*$/i.test(
    text.trim()
  );
}

function isLanguageSwitchCommand(text: string): boolean {
  const raw = text.trim();
  if (!raw) return false;
  const verb =
    '(?:speak|talk|reply|respond|answer|say|switch(?:\\s+the)?(?:\\s+language)?|change(?:\\s+the)?(?:\\s+language)?|use|bol|bolo|bolnu|bolnus|kura|kar|karo)';
  const enTarget = '(?:english|inglish|angreji|angrezi|english\\s+language)';
  const neTarget = '(?:nepali|nepalese|nepaali|nepali\\s+language)';
  const devanagariEn =
    '(?:अं?ग्?रे?य?ज़?ीमा?|अङ्?ग्?रे?य?ज़?ीमा?|इं?ग्?लि?शमा?|इङ्?ग्?लि?शमा?|इं?ग्लिशमा?|इङ्गलिशमा?|इंगलिसमा?)';
  const devanagariNe = '(?:नेपालीमा|नेपाली|नेपालिमा|नेपाली\\s*भाषा|नेपाली\\s*भाषामा)';
  const devaVerb = '(?:बोल|बोल्नु|बोल्नुहोस्|बोल्नुस्|कुरा|गर|स्विच|बदल|चेन्ज|स्पिक|टक)';
  const patterns = [
    new RegExp(
      `${verb}\\s+(?:in\\s+|to\\s+|into\\s+)?(?:language\\s+)?(?:${enTarget}|${neTarget})\\b`,
      'i'
    ),
    new RegExp(
      `\\b(?:${enTarget}|${neTarget})\\s+(?:ma|me|mai|language|bhasha|bol|bolo|bolnu|bolnus|kura|gar)\\b`,
      'i'
    ),
    new RegExp(`${devanagariEn}[\\s\\S]{0,16}?${devaVerb}`),
    new RegExp(`${devanagariNe}[\\s\\S]{0,16}?${devaVerb}`),
    new RegExp(`${devaVerb}[\\s\\S]{0,16}?(?:${devanagariEn}|${devanagariNe})`),
  ];
  if (patterns.some((p) => p.test(raw))) return true;

  // Tolerate ASR garble on short commands like "Beak Nepali" / "Nepali"
  const words = raw.toLowerCase().match(/[a-z\u0900-\u097f]+/g) ?? [];
  if (!words.length || words.length > 4) return false;
  if (
    /\b(?:sale|sales|sold|sell|selling|buy|bought|purchase|stock|price|item|items|product|products|customer|customers|party|parties|ledger|expense|expenses|income|return|returns|record|add|remove|delete|amount|rupees|rs|total|summary|today|yesterday|week|month|report|list|show|check|find|search|what|how|when|who|which|where|why|hello|hi|hey|mark|star|favorite|favourite)\b/i.test(
      raw
    )
  ) {
    return false;
  }
  const neWords = new Set(['nepali', 'nepalese', 'nepaali', 'नेपाली', 'नेपालीमा']);
  const enWords = new Set([
    'english',
    'inglish',
    'angreji',
    'angrezi',
    'angrejee',
    'अंग्रेजी',
    'अङ्ग्रेजी',
    'इंग्लिश',
    'इंग्लिस',
    'इङ्लिस',
  ]);
  return words.some((w) => neWords.has(w) || enWords.has(w));
}

function isQuestionUtterance(text: string): boolean {
  const t = text.trim();
  if (!t) return false;
  if (t.endsWith('?')) return true;
  return /^(?:what|whats|what's|how|how's|when|where|who|which|why|show|list|tell|give|display|search|find|check|do i|did i|can you|could you|please)\b/i.test(
    t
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

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<'All' | LedgerCategory>('All');

  const [showAddModal, setShowAddModal] = useState(false);
  const [entryCategory, setEntryCategory] = useState<LedgerCategory>('Sale');
  const [entryDesc, setEntryDesc] = useState('');
  const [entryParty, setEntryParty] = useState('');
  const [entryAmount, setEntryAmount] = useState('');
  const [entrySource, setEntrySource] = useState<LedgerEntry['source']>('Manual');
  const [entryItem, setEntryItem] = useState('');
  const [entryQty, setEntryQty] = useState('1');

  const [newItemName, setNewItemName] = useState('');
  const [newItemSku, setNewItemSku] = useState('');
  const [newItemStock, setNewItemStock] = useState('10');
  const [newItemReorder, setNewItemReorder] = useState('5');
  const [newItemPrice, setNewItemPrice] = useState('');
  const [newItemSupplier, setNewItemSupplier] = useState('');

  const [editBusinessName, setEditBusinessName] = useState('');
  const [editUsername, setEditUsername] = useState('');
  const [editOwnerName, setEditOwnerName] = useState('');
  const [editBusinessType, setEditBusinessType] = useState<BusinessType>('Retail Shop');

  const [aastraEnabled, setAastraEnabled] = useState(false);
  const [aastraLang, setAastraLang] = useState<'en' | 'ne'>('en');
  const [voiceListening, setVoiceListening] = useState(false);
  const [commandInput, setCommandInput] = useState('');
  const [liveTranscript, setLiveTranscript] = useState('');
  const [lastHeard, setLastHeard] = useState<string | null>(null);
  const [commandResult, setCommandResult] = useState<CommandResult | null>(null);
  const [pendingAction, setPendingAction] = useState<PendingAction | null>(null);
  const [pendingAmountOverride, setPendingAmountOverride] = useState('');
  const [pendingQtyOverride, setPendingQtyOverride] = useState('');
  const recognitionRef = useRef<SpeechRecInstance | null>(null);
  const backendOnlineRef = useRef(false);
  const backendWriteRef = useRef(false);
  const loadAllRef = useRef<() => void>(() => {});
  const runPromptRef = useRef<(prompt: string, options?: { fromBackend?: boolean }) => void>(() => {});

  useEffect(() => {
    if (profile) {
      setEditBusinessName(profile.businessName);
      setEditUsername(profile.username);
      setEditOwnerName(profile.ownerName);
      setEditBusinessType(profile.businessType);
    }
  }, [profile]);

  const loadAll = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetchWorkspace();
      setInventory(data.inventory);
      setLedger(data.ledger);
      setParties(data.parties ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load workspace.');
    } finally {
      setLoading(false);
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
    if (!authReady || !user || !profile) return;
    // Share the signed-in business id with the Python voice bridge so hands-free
    // wake-word activation can call workspace tools before the button is pressed.
    void apiAastraSetOwner();
  }, [authReady, user, profile]);

  useEffect(() => {
    loadAllRef.current = () => {
      void loadAll();
    };
  }, [loadAll]);

  useEffect(() => {
    let active = true;
    void apiAastraState().then((st) => {
      if (active) {
        backendOnlineRef.current = Boolean(st.backend_ready && !st.offline);
        if (st.language === 'en' || st.language === 'ne') setAastraLang(st.language);
      }
    });
    const unsubscribe = apiAastraSubscribeEvents((event) => {
      if (!active) return;
      if (event.type === 'state' && event.state) {
        backendOnlineRef.current = Boolean(event.state.backend_ready && !event.state.offline);
        setVoiceListening(Boolean(event.state.running));
        if (event.state.running) {
          setAastraEnabled(true);
        }
        if (event.state.language === 'en' || event.state.language === 'ne') {
          setAastraLang(event.state.language);
        }
      } else if (event.type === 'language_changed') {
        if (event.language === 'en' || event.language === 'ne') {
          setAastraLang(event.language);
        }
      } else if (event.type === 'wake_word') {
        setAastraEnabled(true);
        setVoiceListening(true);
        if (event.text) setLastHeard(event.text);
      } else if (event.type === 'status' && event.value) {
        if (/wake word|listening|hearing/i.test(event.value)) {
          setAastraEnabled(true);
          setVoiceListening(true);
        } else if (/waiting for/i.test(event.value)) {
          setVoiceListening(false);
        } else if (/stopped/i.test(event.value)) {
          setVoiceListening(false);
          setAastraEnabled(false);
        }
      } else if (event.type === 'tool_call' && event.name) {
        if (BACKEND_WRITE_TOOLS.has(event.name)) {
          backendWriteRef.current = true;
          const resultOk = !event.result || event.result.ok !== false;
          if (resultOk) {
            loadAllRef.current?.();
          }
        }
      } else if (event.type === 'turn' && event.text) {
        if (event.role === 'user') {
          const spoken = event.text.trim();
          if (isWakePhrase(spoken) || isLanguageSwitchCommand(spoken)) {
            // ignore wake phrases and language-switch commands from the transcript parser
          } else if (backendWriteRef.current) {
            setLastHeard(spoken);
          } else {
            runPromptRef.current(spoken, { fromBackend: true });
          }
        } else if (event.role === 'assistant') {
          backendWriteRef.current = false;
          setCommandResult((prev) => ({
            wakeWordDetected: prev?.wakeWordDetected ?? false,
            spokenText: event.text!,
            assistantReply: event.text!,
            pendingAction: prev?.pendingAction ?? null,
          }));
        }
      } else if (event.type === 'error' && event.message) {
        setError(event.message);
      }
    });
    return () => {
      active = false;
      unsubscribe();
      recognitionRef.current?.stop();
    };
  }, []);

  const totals = useMemo(() => computeAccountingTotals(ledger), [ledger]);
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

  const runPromptThroughAastra = useCallback(
    (prompt: string, options?: { fromBackend?: boolean }) => {
      const fromBackend = Boolean(options?.fromBackend);
      const trimmed = prompt.trim();
      if (!trimmed) return;
      setLastHeard(trimmed);
      setLiveTranscript('');
      const result = matchVoiceIntent(
        trimmed,
        {
          inventory,
          ledger,
          messages: [],
          parties,
          lastSearchQuery: trimmed,
        },
        `act-${Date.now()}`
      );
      const questionWithBackend = isQuestionUtterance(trimmed) && backendOnlineRef.current;
      const pending = questionWithBackend ? null : result.pendingAction;
      const displayed: CommandResult = questionWithBackend
        ? { wakeWordDetected: result.wakeWordDetected, spokenText: '', assistantReply: '', pendingAction: null }
        : result;
      setCommandResult(displayed);
      setPendingAction(pending);
      const amt = Number(pending?.payload.amount || 0);
      setPendingAmountOverride(amt > 0 ? String(amt) : '');
      const qty = Number(pending?.payload.units || 0);
      setPendingQtyOverride(
        pending?.intent === 'record_purchase' ? String(qty > 0 ? Math.round(qty) : 1) : ''
      );
      setNotice(null);
      setError(null);

      if (
        !fromBackend &&
        !questionWithBackend &&
        typeof window !== 'undefined' &&
        'speechSynthesis' in window
      ) {
        try {
          window.speechSynthesis.cancel();
          const utter = new SpeechSynthesisUtterance(result.spokenText);
          utter.rate = 1.02;
          window.speechSynthesis.speak(utter);
        } catch {
          // Ignore browser autoplay restrictions silently
        }
      }

      // Typed or browser-recognized commands consult the Python AI backend when they look like
      // a question or a ledger command with no explicit amount. Backend-originated turns came
      // from the live voice agent already, so never call back into the backend for them.
      const shouldConsultBackend =
        !fromBackend &&
        backendOnlineRef.current &&
        (isQuestionUtterance(trimmed) ||
          (result.pendingAction?.intent === 'record_sale' && result.pendingAction.needsAmount));
      if (shouldConsultBackend) {
        void apiAastraSendText(trimmed, false)
          .then((res) => {
            if (res.ok && res.reply) {
              setCommandResult((prev) => ({
                wakeWordDetected: prev?.wakeWordDetected ?? false,
                pendingAction: prev?.pendingAction ?? null,
                spokenText: res.reply,
                assistantReply: res.reply,
              }));
            }
          })
          .catch(() => {
            // Keep local deterministic reply if AI backend call fails
          });
      }
    },
    [inventory, ledger, parties]
  );

  useEffect(() => {
    runPromptRef.current = runPromptThroughAastra;
  }, [runPromptThroughAastra]);

  const toggleAastra = () => {
    if (aastraEnabled) {
      setAastraEnabled(false);
      setVoiceListening(false);
      setLiveTranscript('');
      recognitionRef.current?.stop();
      recognitionRef.current = null;
      void apiAastraStop().catch(() => undefined);
      return;
    }

    setAastraEnabled(true);
    setError(null);

    void apiAastraStart()
      .then((st) => {
        if (st.running) {
          backendOnlineRef.current = true;
          setVoiceListening(true);
          if (st.language === 'en' || st.language === 'ne') setAastraLang(st.language);
          return;
        }
        startBrowserSpeech();
      })
      .catch(() => {
        startBrowserSpeech();
      });
  };

  const changeAastraLanguage = (lang: 'en' | 'ne') => {
    if (lang === aastraLang) return;
    setAastraLang(lang);
    void apiAastraSetLanguage(lang)
      .then((st) => {
        if (st.language === 'en' || st.language === 'ne') setAastraLang(st.language);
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
      showNotice(
        'AASTRA is enabled — microphone speech is unavailable in this browser, so type any command below.'
      );
      return;
    }

    try {
      const recognition = new Rec();
      recognition.lang = 'en-IN';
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
          runPromptThroughAastra(finalText.trim());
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
      showNotice('AASTRA is ready — allow microphone access or type commands below.');
    }
  };

  const handleCommandSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!commandInput.trim()) return;
    setAastraEnabled(true);
    runPromptThroughAastra(commandInput);
    setCommandInput('');
  };

  const handleTryCommandFromGuide = (phrase: string) => {
    setAastraEnabled(true);
    setCommandInput('');
    runPromptThroughAastra(phrase);
  };

  const handleApprovePending = async () => {
    if (!user || !pendingAction) return;
    setBusy(true);
    setError(null);
    try {
      if (pendingAction.intent === 'favorite_party') {
        const partyName = String(pendingAction.payload.partyName || '').trim();
        const role = String(pendingAction.payload.role || 'Customer') as PartyRole;
        const savedParty = await apiSaveParty({
          name: partyName,
          role,
          isFavorite: true,
        });
        setParties((prev) => {
          const exists = prev.some((p) => p.id === savedParty.id);
          return exists
            ? prev.map((p) => (p.id === savedParty.id ? savedParty : p))
            : [savedParty, ...prev];
        });
        setPendingAction(null);
        const favReply = `Starred ${savedParty.name} as a Favorite ${savedParty.role}.`;
        setCommandResult((prev) =>
          prev ? { ...prev, assistantReply: favReply, pendingAction: null } : prev
        );
        showNotice(favReply);
        return;
      }

      const overrideNum = Number(pendingAmountOverride);
      const amount =
        pendingAmountOverride.trim() !== '' && Number.isFinite(overrideNum) && overrideNum > 0
          ? overrideNum
          : Number(pendingAction.payload.amount) || 0;

      if (amount <= 0) {
        setError('Please enter a valid positive amount before approving.');
        setBusy(false);
        return;
      }

      const category = String(pendingAction.payload.category || 'Sale') as LedgerCategory;
      const description = String(
        pendingAction.payload.description || `Voice-logged ${category.toLowerCase()}`
      );
      const partyName = String(pendingAction.payload.partyName || '').trim();
      const partyRole = (String(pendingAction.payload.partyRole || '') as PartyRole) || undefined;
      const source: LedgerEntry['source'] =
        pendingAction.intent === 'scan_invoice' ? 'Invoice OCR' : 'Voice';
      const today = new Date().toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });

      const sku = String(pendingAction.payload.sku || '');
      const parsedUnits = Number(pendingAction.payload.units) || 0;
      const isPurchase = category === 'Purchase';
      const itemName = String(pendingAction.payload.itemName || '').trim();
      const qtyOverrideNum = Number(pendingQtyOverride);
      const purchaseUnits = Math.max(
        1,
        Math.round(
          pendingQtyOverride.trim() !== '' &&
            Number.isFinite(qtyOverrideNum) &&
            qtyOverrideNum > 0
            ? qtyOverrideNum
            : parsedUnits || 1
        )
      );

      const { entry: savedEntry, party: upsertedParty, stockItem } = await apiAddLedgerEntry({
        description,
        category,
        amount,
        source,
        date: today,
        ...(partyName ? { partyName, partyRole } : {}),
        ...(isPurchase
          ? {
              ...(itemName ? { itemName } : {}),
              ...(sku ? { sku } : {}),
              units: purchaseUnits,
            }
          : {}),
      });
      setLedger((prev) => [savedEntry, ...prev]);
      if (upsertedParty) {
        setParties((prev) =>
          prev.some((p) => p.id === upsertedParty.id) ? prev : [upsertedParty, ...prev]
        );
      }
      if (stockItem && isPurchase) {
        setInventory((prev) =>
          prev.some((i) => i.id === stockItem.id)
            ? prev.map((i) => (i.id === stockItem.id ? stockItem : i))
            : [stockItem, ...prev]
        );
      }

      if (pendingAction.intent === 'record_sale' && sku && parsedUnits > 0) {
        const match = inventory.find((i) => i.sku === sku);
        if (match) {
          const nextStock = Math.max(0, match.stock - parsedUnits);
          await apiUpdateInventoryStock(match.id, nextStock);
          setInventory((prev) =>
            prev.map((i) => (i.id === match.id ? { ...i, stock: nextStock } : i))
          );
        }
      }
      let savedReply = partyName
        ? `Saved ${formatCurrency(amount)} ${category} for ${partyName} to your ledger.`
        : `Saved ${formatCurrency(amount)} ${category} to your ledger.`;
      if (isPurchase && stockItem) {
        savedReply = `${savedReply} Added ${purchaseUnits} × ${stockItem.name} to stock (now ${stockItem.stock} in stock).`;
      }
      showNotice(savedReply);
      setCommandResult((prev) =>
        prev ? { ...prev, assistantReply: savedReply, pendingAction: null } : prev
      );
      setPendingAction(null);
      setPendingAmountOverride('');
      setPendingQtyOverride('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save entry.');
    } finally {
      setBusy(false);
    }
  };

  const openManualAdd = (presetCategory: LedgerCategory = 'Sale') => {
    setEntryCategory(presetCategory);
    setEntryDesc('');
    setEntryParty('');
    setEntryAmount('');
    setEntrySource('Manual');
    setEntryItem('');
    setEntryQty('1');
    setShowAddModal(true);
    setError(null);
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
      const today = new Date().toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
      const cleanParty = entryParty.trim();
      const isPurchase = entryCategory === 'Purchase';
      const qtyNum = Number(entryQty);
      const purchaseUnits = Math.max(
        1,
        Math.round(Number.isFinite(qtyNum) && qtyNum > 0 ? qtyNum : 1)
      );
      const selectedItem =
        isPurchase && entryItem ? inventory.find((item) => item.id === entryItem) : undefined;
      const { entry: created, party: upsertedParty, stockItem } = await apiAddLedgerEntry({
        description: entryDesc.trim(),
        category: entryCategory,
        amount: amountNum,
        source: entrySource,
        date: today,
        ...(cleanParty ? { partyName: cleanParty } : {}),
        ...(isPurchase
          ? {
              units: purchaseUnits,
              ...(selectedItem ? { sku: selectedItem.sku, itemName: selectedItem.name } : {}),
            }
          : {}),
      });
      setLedger((prev) => [created, ...prev]);
      if (upsertedParty) {
        setParties((prev) =>
          prev.some((p) => p.id === upsertedParty.id) ? prev : [upsertedParty, ...prev]
        );
      }
      if (stockItem && isPurchase) {
        setInventory((prev) =>
          prev.some((i) => i.id === stockItem.id)
            ? prev.map((i) => (i.id === stockItem.id ? stockItem : i))
            : [stockItem, ...prev]
        );
      }
      setShowAddModal(false);
      showNotice(
        `Added ${created.category} (${formatCurrency(created.amount)}).` +
          (stockItem && isPurchase
            ? ` Added ${purchaseUnits} × ${stockItem.name} to stock (now ${stockItem.stock}).`
            : '')
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save entry.');
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteLedger = async (id: string) => {
    if (!user) return;
    try {
      await apiDeleteLedgerEntry(id);
      setLedger((prev) => prev.filter((row) => row.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete entry.');
    }
  };

  const handleTogglePartyFavoriteByName = async (partyName: string, category: LedgerCategory) => {
    const existing = parties.find((p) => p.name.toLowerCase() === partyName.toLowerCase());
    try {
      if (existing) {
        const updated = await apiUpdateParty(existing.id, { isFavorite: !existing.isFavorite });
        setParties((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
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
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save contact.');
    } finally {
      setBusy(false);
    }
  };

  const handleTogglePartyFavorite = async (party: PartyContact) => {
    try {
      const updated = await apiUpdateParty(party.id, { isFavorite: !party.isFavorite });
      setParties((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update favorite.');
    }
  };

  const handleDeleteParty = async (id: string) => {
    try {
      await apiDeleteParty(id);
      setParties((prev) => prev.filter((p) => p.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete contact.');
    }
  };

  const handleAddInventory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user) return;
    if (newItemName.trim().length < 2 || !newItemPrice) {
      setError('Enter a product name and unit price.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const created = await apiAddInventoryItem({
        name: newItemName,
        sku: newItemSku || newItemName.slice(0, 8),
        category: 'General',
        stock: Number(newItemStock) || 0,
        reorderAt: Number(newItemReorder) || 5,
        unitPrice: Number(newItemPrice) || 0,
        supplier: newItemSupplier || 'Local Supplier',
      });
      setInventory((prev) => [created, ...prev]);
      setNewItemName('');
      setNewItemSku('');
      setNewItemPrice('');
      setNewItemSupplier('');
      showNotice(`Added "${created.name}" to stock.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not add item.');
    } finally {
      setBusy(false);
    }
  };

  const handleAdjustStock = async (item: InventoryItem, delta: number) => {
    if (!user) return;
    const nextStock = Math.max(0, item.stock + delta);
    try {
      await apiUpdateInventoryStock(item.id, nextStock);
      setInventory((prev) =>
        prev.map((row) => (row.id === item.id ? { ...row, stock: nextStock } : row))
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update stock.');
    }
  };

  const handleDeleteInventory = async (id: string) => {
    if (!user) return;
    try {
      await apiDeleteInventoryItem(id);
      setInventory((prev) => prev.filter((row) => row.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete item.');
    }
  };

  const handleLoadStarter = async () => {
    if (!user) return;
    setBusy(true);
    setError(null);
    try {
      await apiLoadStarterRecords();
      await loadAll();
      showNotice('Loaded starter ledger, stock items, and favorite contacts.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load starter entries.');
    } finally {
      setBusy(false);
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
    { label: 'Gross Profit', value: Math.max(0, totals.grossProfit), color: '#1c5e3a' },
  ];
  const maxSummary = Math.max(...summaryRows.map((r) => Math.abs(r.value)), 1);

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
        <header className="bg-white/90 backdrop-blur-md border border-[#dde4ea] squircle-lg px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3 shadow-[0_6px_24px_-16px_rgba(16,27,34,0.12)]">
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

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => openManualAdd('Sale')}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 squircle-btn bg-[#cdfa2e] text-[#0e1710] text-[13px] font-semibold hover:bg-[#bef015] transition-colors whitespace-nowrap cursor-pointer"
            >
              <Plus className="w-4 h-4 stroke-[2.3]" />
              Add Entry
            </button>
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
              {activeTab === 'commands' && 'Commands'}
              {activeTab === 'profile' && 'Profile'}
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-6 sm:gap-9">
            <div className="flex items-center gap-2.5">
              <span className="font-mono tabular-nums text-[22px] font-medium text-[#101b22]">
                {formatCurrency(totals.netSales)}
              </span>
              <div className="leading-tight">
                <MiniSparkBars color="#1c5e3a" pattern={[6, 10, 8, 14, 12, 16, 13]} />
                <p className="text-[11px] text-[#60717d]">Net Sales</p>
              </div>
            </div>
            <div className="flex items-center gap-2.5">
              <span className="font-mono tabular-nums text-[22px] font-medium text-[#101b22]">
                {formatCurrency(totals.netPurchases)}
              </span>
              <div className="leading-tight">
                <MiniSparkBars color="#5c7e98" pattern={[12, 9, 14, 8, 11, 7, 10]} />
                <p className="text-[11px] text-[#60717d]">Net Purchases</p>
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
                <MiniSparkBars color="#101b22" pattern={[8, 12, 10, 14, 16, 12, 15]} />
                <p className="text-[11px] text-[#60717d]">Net Balance</p>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {ledger.length === 0 && inventory.length === 0 && (
              <button
                type="button"
                disabled={busy}
                onClick={handleLoadStarter}
                className="px-3.5 py-2 squircle-btn bg-white border border-[#cfd8e0] text-[13px] font-medium text-[#101b22] hover:bg-[#f4f7f9] transition-colors cursor-pointer"
              >
                Load starter entries
              </button>
            )}
          </div>
        </div>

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

        <div className="flex flex-col xl:flex-row gap-4 items-start">
          <div className="flex-1 min-w-0 flex flex-col gap-4">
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
                                    {entry.category}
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
                              <td
                                colSpan={6}
                                className="py-12 text-center text-[13.5px] text-[#60717d]"
                              >
                                No entries match this view. Click <strong>Add manual entry</strong>{' '}
                                or enable <strong>AASTRA</strong> on the right to log by voice.
                              </td>
                            </tr>
                          )}
                        </tbody>
                      </table>
                    </div>
                  </section>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <section className="bg-white border border-[#dde4ea] squircle-lg p-5">
                      <div className="flex items-baseline justify-between mb-4">
                        <div>
                          <p className="text-[12px] font-medium text-[#60717d]">
                            Category Breakdown
                          </p>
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
                          const pct = Math.max(8, Math.round((bar.value / maxBarValue) * 100));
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
                          <p className="text-[12px] font-medium text-[#60717d]">
                            Financial Trackers
                          </p>
                          <p className="font-mono tabular-nums text-[22px] font-medium text-[#101b22] mt-0.5">
                            {formatCurrency(totals.grossProfit)}{' '}
                            <span className="font-sans text-[12px] font-normal text-[#60717d]">
                              gross margin
                            </span>
                          </p>
                        </div>
                      </div>
                      <div className="space-y-3">
                        {summaryRows.map((row) => {
                          const pct = Math.max(
                            4,
                            Math.round((Math.abs(row.value) / maxSummary) * 100)
                          );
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
                    ledger={ledger}
                    busy={busy}
                    onAddParty={handleAddParty}
                    onToggleFavorite={handleTogglePartyFavorite}
                    onDeleteParty={handleDeleteParty}
                  />
                </motion.div>
              )}

              {activeTab === 'commands' && (
                <motion.div
                  key="tab-commands"
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.2, ease: EASE_SMOOTH }}
                  className="flex-1 flex flex-col"
                >
                  <CommandsTab onTryCommand={handleTryCommandFromGuide} />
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
                            <td className="py-3 px-3 font-medium text-[#101b22]">
                              {row.description}
                            </td>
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
                            <td className="py-3 px-3 font-medium text-[#101b22]">
                              {row.description}
                            </td>
                            <td className="py-3 px-3">
                              <span
                                className={`px-2.5 py-0.5 squircle-btn text-[11.5px] font-medium ${CATEGORY_BADGE_CLASS[row.category]}`}
                              >
                                {row.category}
                              </span>
                            </td>
                            <td
                              className={`py-3 pl-3 text-right font-mono tabular-nums font-medium ${
                                row.category === 'Purchase Return'
                                  ? 'text-[#1c5e3a]'
                                  : 'text-[#9a4a12]'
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
                  <form
                    onSubmit={handleAddInventory}
                    className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5"
                  >
                    <input
                      type="text"
                      placeholder="Item name"
                      value={newItemName}
                      onChange={(e) => setNewItemName(e.target.value)}
                      className="lg:col-span-2 px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
                    />
                    <input
                      type="text"
                      placeholder="SKU"
                      value={newItemSku}
                      onChange={(e) => setNewItemSku(e.target.value)}
                      className="px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
                    />
                    <input
                      type="number"
                      min="0"
                      placeholder="Qty"
                      value={newItemStock}
                      onChange={(e) => setNewItemStock(e.target.value)}
                      className="px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px] focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#101b22]"
                    />
                    <input
                      type="number"
                      min="0"
                      placeholder="Price (₹)"
                      value={newItemPrice}
                      onChange={(e) => setNewItemPrice(e.target.value)}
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
                      type="text"
                      placeholder="Supplier (optional)"
                      value={newItemSupplier}
                      onChange={(e) => setNewItemSupplier(e.target.value)}
                      className="lg:col-span-2 px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px]"
                    />
                    <input
                      type="number"
                      min="0"
                      placeholder="Low alert at"
                      value={newItemReorder}
                      onChange={(e) => setNewItemReorder(e.target.value)}
                      className="px-3 py-2 squircle-sm bg-[#f4f7f9] text-[13.5px]"
                    />
                  </form>

                  <div className="overflow-x-auto border-t border-[#eef2f5]">
                    <table className="w-full text-left min-w-[540px] text-[13.5px]">
                      <tbody className="divide-y divide-[#f1f5f7]">
                        {inventory.map((item) => {
                          const isLow = item.stock <= item.reorderAt;
                          return (
                            <tr key={item.id}>
                              <td className="py-3.5 pr-3 font-medium text-[#101b22]">
                                {item.name}
                              </td>
                              <td className="py-3.5 px-3 font-mono text-[12px] text-[#60717d]">
                                {item.sku}
                              </td>
                              <td className="py-3.5 px-3 text-right font-mono tabular-nums">
                                {formatCurrency(item.unitPrice)}
                              </td>
                              <td className="py-3.5 px-3 text-right">
                                <div className="inline-flex items-center gap-2 font-mono tabular-nums">
                                  <button
                                    type="button"
                                    onClick={() => handleAdjustStock(item, -1)}
                                    className="w-6 h-6 squircle-sm border border-[#d5dee5] hover:bg-[#f4f7f9] cursor-pointer"
                                  >
                                    −
                                  </button>
                                  <span className="min-w-[2ch] text-center">{item.stock}</span>
                                  <button
                                    type="button"
                                    onClick={() => handleAdjustStock(item, 1)}
                                    className="w-6 h-6 squircle-sm border border-[#d5dee5] hover:bg-[#f4f7f9] cursor-pointer"
                                  >
                                    +
                                  </button>
                                </div>
                              </td>
                              <td className="py-3.5 px-3 text-right text-[12px]">
                                <span
                                  className={
                                    isLow ? 'font-semibold text-[#9a4a12]' : 'text-[#60717d]'
                                  }
                                >
                                  {isLow ? 'Low stock' : 'In stock'}
                                </span>
                              </td>
                              <td className="py-3.5 pl-2 text-right">
                                <button
                                  type="button"
                                  aria-label={`Delete ${item.name}`}
                                  onClick={() => handleDeleteInventory(item.id)}
                                  className="p-1 text-[#95a3ae] hover:text-[#b44323] cursor-pointer"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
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

          <motion.aside
            layout
            data-aastra-state={aastraEnabled ? 'enabled' : 'off'}
            transition={{ type: 'spring', stiffness: 260, damping: 26 }}
            className={`aastra-rail-gradient text-white squircle-lg p-6 flex flex-col gap-5 shadow-[0_18px_40px_-28px_rgba(0,0,0,0.45)] shrink-0 transition-[width,padding,box-shadow] duration-300 ease-out w-full xl:sticky xl:top-5 xl:self-start ${
              aastraEnabled ? 'xl:w-[440px] xl:p-7 ring-1 ring-[#cdfa2e]/50' : 'xl:w-[348px]'
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="font-display text-[15px] font-semibold tracking-[-0.01em]">
                AASTRA Voice
              </span>
              <span className="inline-flex items-center gap-2 text-[12px] text-white/85">
                <span
                  className={`w-2 h-2 rounded-full transition-colors ${
                    aastraEnabled ? 'bg-[#cdfa2e] animate-pulse' : 'bg-white/35'
                  }`}
                />
                {aastraEnabled ? (voiceListening ? 'Listening live' : 'Active') : 'Off'}
              </span>
            </div>

            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] uppercase tracking-[0.14em] text-white/55">
                Speaking language
              </span>
              <div className="inline-flex rounded-full bg-white/10 p-0.5 border border-white/15">
                <button
                  type="button"
                  onClick={() => changeAastraLanguage('en')}
                  aria-pressed={aastraLang === 'en'}
                  className={`px-3 py-1 rounded-full text-[12px] font-semibold transition-colors cursor-pointer ${
                    aastraLang === 'en'
                      ? 'bg-[#cdfa2e] text-[#0e1710]'
                      : 'text-white/75 hover:text-white'
                  }`}
                >
                  English
                </button>
                <button
                  type="button"
                  onClick={() => changeAastraLanguage('ne')}
                  aria-pressed={aastraLang === 'ne'}
                  className={`px-3 py-1 rounded-full text-[12px] font-semibold transition-colors cursor-pointer ${
                    aastraLang === 'ne'
                      ? 'bg-[#cdfa2e] text-[#0e1710]'
                      : 'text-white/75 hover:text-white'
                  }`}
                >
                  नेपाली
                </button>
              </div>
            </div>

            <div className="flex flex-col items-center text-center py-2">
              <div className="relative flex items-center justify-center">
                {aastraEnabled && (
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
                  layout
                  whileTap={{ scale: 0.95 }}
                  animate={{
                    width: aastraEnabled ? 152 : 132,
                    height: aastraEnabled ? 152 : 132,
                  }}
                  transition={{ type: 'spring', stiffness: 300, damping: 24 }}
                  onClick={toggleAastra}
                  aria-pressed={aastraEnabled}
                  className={`relative squircle-xl flex flex-col items-center justify-center gap-2.5 transition-colors duration-300 cursor-pointer focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#cdfa2e]/50 ${
                    aastraEnabled
                      ? 'bg-[#cdfa2e] text-[#0e1710] shadow-[0_18px_46px_-10px_rgba(205,250,46,0.5)]'
                      : 'bg-white/12 text-white border border-white/25 hover:bg-white/18 backdrop-blur-md'
                  }`}
                >
                  {aastraEnabled ? (
                    <>
                      <Mic className="w-10 h-10 stroke-[2.2]" />
                      <span className="font-display text-[13px] font-bold tracking-[-0.01em]">
                        AASTRA ON
                      </span>
                    </>
                  ) : (
                    <>
                      <Power className="w-8 h-8 stroke-[2]" />
                      <span className="font-display text-[13px] font-semibold tracking-[-0.01em]">
                        Enable AASTRA
                      </span>
                    </>
                  )}
                </motion.button>
              </div>

              <div className="mt-4 h-6 flex items-center justify-center">
                {aastraEnabled ? (
                  <VoiceBars active={true} dark={true} />
                ) : (
                  <p className="text-[13px] text-white/75 max-w-[250px]">
                    Tap to turn on voice listening and speak anytime to manage your ledger
                    hands-free.
                  </p>
                )}
              </div>

              <AnimatePresence>
                {(aastraEnabled || liveDisplayText) && (
                  <motion.div
                    initial={{ opacity: 0, height: 0, y: 6 }}
                    animate={{ opacity: 1, height: 'auto', y: 0 }}
                    exit={{ opacity: 0, height: 0, y: -4 }}
                    transition={{ duration: 0.25, ease: EASE_SMOOTH }}
                    className="mt-3 w-full text-left overflow-hidden"
                  >
                    <div className="squircle-md bg-white/[0.11] border border-white/18 p-3.5 backdrop-blur-sm">
                      <div className="flex items-center justify-between text-[11px] uppercase tracking-[0.06em] text-white/65 mb-1.5">
                        <span>
                          {isActivelyTypingOrSpeaking ? 'Hearing / typing live' : 'Last command'}
                        </span>
                        {commandResult?.wakeWordDetected && !isActivelyTypingOrSpeaking && (
                          <span className="text-[#cdfa2e] font-semibold">Wake word heard</span>
                        )}
                      </div>
                      <p
                        aria-live="polite"
                        className="font-display text-[14.5px] leading-[1.45] text-white min-h-[24px]"
                      >
                        {liveDisplayText ? (
                          <>
                            &ldquo;{liveDisplayText}&rdquo;
                            {isActivelyTypingOrSpeaking && (
                              <span
                                aria-hidden="true"
                                className="inline-block w-[2px] h-4 bg-[#cdfa2e] ml-1 align-middle animate-pulse"
                              />
                            )}
                          </>
                        ) : (
                          <span className="text-white/50">
                            Say &ldquo;Aastra Ram bought 3 packets of biscuits from us&rdquo;...
                          </span>
                        )}
                      </p>
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>

              {commandResult && (
                <p className="mt-3 text-[13px] leading-[1.5] text-white/92">
                  {commandResult.assistantReply}
                </p>
              )}

              <AnimatePresence>
                {pendingAction && (
                  <motion.div
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -6 }}
                    transition={{ duration: 0.2, ease: EASE_SMOOTH }}
                    className="mt-4 w-full text-left bg-white text-[#101b22] squircle-md p-4 shadow-lg space-y-3"
                  >
                    <div>
                      <p className="font-display text-[14.5px] font-semibold">
                        {pendingAction.title}
                      </p>
                      <p className="mt-0.5 text-[12px] text-[#526370] leading-[1.45]">
                        {pendingAction.summary}
                      </p>
                      {pendingAction.intent === 'record_purchase' &&
                        pendingAction.payload.itemName && (
                          <p className="mt-1 text-[12px] font-medium text-[#1c5e3a]">
                            Stock item: {String(pendingAction.payload.itemName)}
                          </p>
                        )}
                    </div>

                    {pendingAction.intent !== 'favorite_party' && (
                      <div>
                        <label
                          htmlFor="pending-amount-input"
                          className="block text-[11px] font-medium uppercase tracking-[0.04em] text-[#60717d] mb-1"
                        >
                          {pendingAction.needsAmount ? 'Enter amount (₹) to save' : 'Amount (₹)'}
                        </label>
                        <input
                          id="pending-amount-input"
                          type="number"
                          min="1"
                          step="0.01"
                          value={pendingAmountOverride}
                          onChange={(e) => setPendingAmountOverride(e.target.value)}
                          placeholder="e.g. 90"
                          className="w-full px-3 py-2 squircle-sm border border-[#cfd8e0] font-mono tabular-nums text-[14px] text-[#101b22] focus:outline-none focus:border-[#101b22]"
                        />
                      </div>
                    )}

                    {pendingAction.intent === 'record_purchase' && (
                      <div>
                        <label
                          htmlFor="pending-qty-input"
                          className="block text-[11px] font-medium uppercase tracking-[0.04em] text-[#60717d] mb-1"
                        >
                          Quantity purchased (added to stock)
                        </label>
                        <input
                          id="pending-qty-input"
                          type="number"
                          min="1"
                          step="1"
                          value={pendingQtyOverride}
                          onChange={(e) => setPendingQtyOverride(e.target.value)}
                          placeholder="e.g. 10"
                          className="w-full px-3 py-2 squircle-sm border border-[#cfd8e0] font-mono tabular-nums text-[14px] text-[#101b22] focus:outline-none focus:border-[#101b22]"
                        />
                      </div>
                    )}

                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={handleApprovePending}
                        className="flex-1 inline-flex items-center justify-center gap-1.5 py-2 px-3 squircle-sm bg-[#101b22] text-white text-[12.5px] font-medium hover:bg-[#1e2e3a] cursor-pointer"
                      >
                        <Check className="w-3.5 h-3.5" />
                        Approve &amp; Save
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setPendingAction(null);
                          setPendingAmountOverride('');
                          setPendingQtyOverride('');
                        }}
                        className="py-2 px-3 squircle-sm bg-[#f0f4f7] text-[#526370] text-[12.5px] hover:text-[#101b22] cursor-pointer"
                      >
                        Cancel
                      </button>
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>

            <form onSubmit={handleCommandSubmit} className="space-y-2">
              <div className="flex gap-2">
                <input
                  type="text"
                  value={commandInput}
                  onChange={(e) => setCommandInput(e.target.value)}
                  placeholder='Say or type "Aastra Ram bought 3..."'
                  aria-label="Voice command input"
                  className="flex-1 min-w-0 px-3.5 py-2.5 squircle-sm bg-white/10 border border-white/18 text-[13px] text-white placeholder:text-white/55 focus:outline-none focus:border-[#cdfa2e]"
                />
                <button
                  type="submit"
                  className="px-4 py-2.5 squircle-sm bg-[#cdfa2e] text-[#0e1710] text-[13px] font-semibold hover:bg-[#bef015] shrink-0 cursor-pointer"
                >
                  Run
                </button>
              </div>
              <button
                type="button"
                onClick={() => setActiveTab('commands')}
                className="text-[11.5px] text-white/65 hover:text-[#cdfa2e] transition-colors cursor-pointer"
              >
                View all voice commands →
              </button>
            </form>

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

        <footer className="mt-2 px-2 py-3 flex flex-wrap items-center justify-between gap-3 border-t border-[#d8e1e8]">
          <div className="flex items-center gap-2.5 text-[12.5px] text-[#60717d]">
            <AastraLogo surface="auto" height={19} alt="AASTRA" />
            <span>Voice Ledger Workspace</span>
          </div>
          <ThemeToggle />
        </footer>
      </div>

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
              className="w-full max-w-md bg-white squircle-xl p-6 sm:p-7 shadow-2xl border border-[#dfe6ec] space-y-4"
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
                      onClick={() => setEntryCategory(cat)}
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

              <div>
                <label
                  htmlFor="m-desc"
                  className="block text-[12.5px] font-medium text-[#526370] mb-1"
                >
                  Description
                </label>
                <input
                  id="m-desc"
                  type="text"
                  value={entryDesc}
                  onChange={(e) => setEntryDesc(e.target.value)}
                  placeholder="e.g. 3 packets of biscuits"
                  className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] text-[14px] focus:outline-none focus:bg-white focus:border-[#101b22]"
                />
              </div>

              {entryCategory === 'Purchase' && (
                <div className="rounded-xl bg-[#f2f7ec] border border-[#d9e6c3] p-3.5 space-y-3">
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label
                        htmlFor="m-item"
                        className="block text-[12px] font-medium text-[#526370] mb-1"
                      >
                        Add to stock item
                      </label>
                      <select
                        id="m-item"
                        value={entryItem}
                        onChange={(e) => setEntryItem(e.target.value)}
                        className="w-full px-3 py-2.5 squircle-sm border border-[#d5dee5] bg-white text-[13.5px] focus:outline-none focus:border-[#101b22]"
                      >
                        <option value="">Auto-match description</option>
                        {inventory.map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.name} ({item.stock} in stock)
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label
                        htmlFor="m-qty"
                        className="block text-[12px] font-medium text-[#526370] mb-1"
                      >
                        Quantity purchased
                      </label>
                      <input
                        id="m-qty"
                        type="number"
                        min="1"
                        step="1"
                        value={entryQty}
                        onChange={(e) => setEntryQty(e.target.value)}
                        placeholder="e.g. 10"
                        className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] bg-white font-mono tabular-nums text-[14px] focus:outline-none focus:border-[#101b22]"
                      />
                    </div>
                  </div>
                  <p className="text-[11.5px] text-[#526370] leading-[1.45]">
                    Purchases are added to stock automatically. Choose an existing item, or leave
                    auto-match to match or create a stock item from the description.
                  </p>
                </div>
              )}

              <div>
                <label
                  htmlFor="m-party"
                  className="block text-[12.5px] font-medium text-[#526370] mb-1"
                >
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
                  <label
                    htmlFor="m-amt"
                    className="block text-[12.5px] font-medium text-[#526370] mb-1"
                  >
                    Amount (₹)
                  </label>
                  <input
                    id="m-amt"
                    type="number"
                    min="1"
                    step="0.01"
                    value={entryAmount}
                    onChange={(e) => setEntryAmount(e.target.value)}
                    placeholder="0"
                    className="w-full px-3.5 py-2.5 squircle-sm border border-[#d5dee5] bg-[#f9fbfc] font-mono tabular-nums text-[14px] focus:outline-none focus:bg-white focus:border-[#101b22]"
                  />
                </div>
                <div>
                  <label
                    htmlFor="m-src"
                    className="block text-[12.5px] font-medium text-[#526370] mb-1"
                  >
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
