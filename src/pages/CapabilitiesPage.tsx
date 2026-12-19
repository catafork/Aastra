import { useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  COMMAND_GUIDE,
  formatCurrency,
  matchVoiceIntent,
  type AastraWorkspaceState,
} from '../utils/aastraEngine';
import { EASE_SMOOTH, RevealBlock } from '../components/common/MotionPrimitives';
import { PageHeroHeader } from '../components/layout/PageHeroHeader';
import type { PageId } from '../types';

const PREVIEW_WORKSPACE_STATE: AastraWorkspaceState = {
  lastSearchQuery: null,
  inventory: [
    {
      id: 'inv-1',
      sku: 'SNK-001',
      name: 'Biscuits',
      category: 'Snacks & Noodles',
      stock: 240,
      reorderAt: 40,
      unitPrice: 25,
      unit: 'packet',
      supplier: 'Nepal Biscuit & Bakery Depot',
    },
    {
      id: 'inv-2',
      sku: 'DRY-001',
      name: 'Whole Milk',
      category: 'Dairy & Confectionery',
      stock: 24,
      reorderAt: 6,
      unitPrice: 350,
      unit: 'Gallon',
      supplier: 'Lalitpur Dairy Depot',
    },
  ],
  ledger: [],
  messages: [],
};

interface CapabilitiesPageProps {
  onNavigate: (page: PageId) => void;
}

const CAPABILITIES_HEADER_IMAGE =
  '/src/assets/images/capabilities_header_bleed_1797703635869.jpg';

const PREVIEW_TABS = [
  {
    id: 'sale',
    label: 'Sale',
    phrase: 'Aastra Ram bought 3 packets of biscuits from us',
  },
  {
    id: 'return',
    label: 'Purchase return',
    phrase: 'Aastra returned 600 of damaged cartons to Metro Traders',
  },
  {
    id: 'expense',
    label: 'Expense',
    phrase: 'Aastra paid 2400 for electricity bill',
  },
] as const;

const CORE_PILLARS = [
  {
    index: '01',
    title: 'Six-way ledger separation',
    body: 'Sales, sales returns, purchases, purchase returns, expenses, and other income stay cleanly separated so net totals and cash flow never blur together.',
  },
  {
    index: '02',
    title: 'Honest returns handling',
    body: 'Log customer refunds and damaged supplier cartons in plain speech without overwriting original gross sales or distorting monthly margins.',
  },
];

const WORKSPACE_INDEX = [
  {
    index: '03',
    title: 'Stock counts & low-shelf alerts',
    body: 'Every product carries a reorder threshold and linked supplier. Matched voice sales deduct units only after your confirmation.',
  },
  {
    index: '04',
    title: 'Favorite customers & retailers',
    body: 'Star repeat buyers and regular suppliers so your most active relationships stay pinned at the top of the Parties directory.',
  },
  {
    index: '05',
    title: 'Readable commands guide',
    body: 'Every supported spoken phrase is documented right inside your workspace so staff know exactly what to say.',
  },
];

const EXAMPLE_GROUPS = [
  'Sales',
  'Returns',
  'Purchases',
  'Expenses & Income',
  'Favorites',
  'Stock',
] as const;

export function CapabilitiesPage({ onNavigate }: CapabilitiesPageProps) {
  const [activePreviewId, setActivePreviewId] = useState<(typeof PREVIEW_TABS)[number]['id']>('sale');
  const [selectedGroup, setSelectedGroup] = useState<(typeof EXAMPLE_GROUPS)[number]>('Sales');
  const [stockImgFailed, setStockImgFailed] = useState(false);

  const activePreview =
    PREVIEW_TABS.find((t) => t.id === activePreviewId) ?? PREVIEW_TABS[0];
  const previewResult = matchVoiceIntent(activePreview.phrase, PREVIEW_WORKSPACE_STATE, 'preview');
  const examples = COMMAND_GUIDE.filter((c) => c.group === selectedGroup);

  return (
    <div className="bg-[#f4f7f9] min-h-screen">
      {/* Unique Stockroom Full-Bleed Header */}
      <PageHeroHeader
        activePage="capabilities"
        onNavigate={onNavigate}
        imageSrc={CAPABILITIES_HEADER_IMAGE}
        imageAlt="Minimalist brushed aluminum retail shelving with stone-grey and kraft storage cartons in cool morning daylight"
        objectPositionClassName="object-[74%_center]"
        scrimClassName="bg-[linear-gradient(96deg,rgba(11,16,20,0.9)_0%,rgba(14,20,25,0.68)_46%,rgba(14,20,25,0.22)_76%,rgba(11,16,20,0.25)_100%)]"
        fallbackClassName="bg-[radial-gradient(circle_at_76%_42%,#5c6a74_0%,#243038_48%,#11161a_100%)]"
        eyebrow="Capabilities"
        title="Everything needed for daily shop bookkeeping"
        description="Voice entry when your hands are busy, manual controls when you prefer typing, and separated totals across every ledger category."
        ctaLabel="Open workspace"
        onCtaClick={() => onNavigate('login')}
      />

      {/* Band 1: Asymmetric Bento — Tabbed View-Only Phrase Example + Stacked Editorial Rows */}
      <section className="px-6 sm:px-10 lg:px-14 pt-14 sm:pt-16 pb-12">
        <div className="mx-auto max-w-[1260px] grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
          <RevealBlock className="lg:col-span-7 rounded-[24px] bg-[#0f1a21] dark:bg-[#17171c] text-white p-7 sm:p-9 flex flex-col justify-between gap-8 border border-[#1d2c36] dark:border-[#2a2a32]">
            <div>
              <p className="text-[13px] font-medium text-[#cdfa2e]">Voice ledger entry</p>
              <h2 className="mt-3 font-display text-[25px] sm:text-[30px] font-semibold tracking-[-0.025em] leading-[1.15]">
                How spoken phrases map to ledger entries
              </h2>
              <p className="mt-2.5 text-[14.5px] leading-[1.6] text-white/75 max-w-[520px]">
                Every spoken line is structured into a clear draft and waits for your review inside
                the workspace before saving.
              </p>

              {/* View-based tabs only */}
              <div
                role="tablist"
                aria-label="Example entry types"
                className="mt-6 inline-flex flex-wrap gap-1 p-1 bg-white/[0.06] border border-white/10 squircle-btn"
              >
                {PREVIEW_TABS.map((tab) => {
                  const active = tab.id === activePreviewId;
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      onClick={() => setActivePreviewId(tab.id)}
                      className={`relative px-3.5 py-2 squircle-btn text-[13px] font-medium whitespace-nowrap transition-colors cursor-pointer ${
                        active ? 'text-[#0e1710]' : 'text-white/75 hover:text-white'
                      }`}
                    >
                      {active && (
                        <motion.span
                          layoutId="cap-preview-tab"
                          transition={{ duration: 0.2, ease: EASE_SMOOTH }}
                          className="absolute inset-0 bg-[#cdfa2e] squircle-btn"
                        />
                      )}
                      <span className="relative z-10">{tab.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <AnimatePresence mode="wait">
              <motion.div
                key={activePreview.id}
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -4 }}
                transition={{ duration: 0.18, ease: EASE_SMOOTH }}
                className="rounded-[18px] bg-white/[0.06] border border-white/12 p-5 space-y-4"
              >
                <p className="font-display text-[17px] font-medium text-white leading-[1.4]">
                  &ldquo;{activePreview.phrase}&rdquo;
                </p>

                <div className="pt-4 border-t border-white/10 grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div>
                    <p className="text-[12px] text-white/55">Category</p>
                    <p className="mt-1 font-display text-[15px] font-semibold text-white">
                      {String(previewResult.pendingAction?.payload.category ?? 'Check')}
                    </p>
                  </div>
                  <div>
                    <p className="text-[12px] text-white/55">Party</p>
                    <p className="mt-1 font-display text-[15px] font-semibold text-white">
                      {String(previewResult.pendingAction?.payload.partyName ?? 'General')}
                    </p>
                  </div>
                  <div>
                    <p className="text-[12px] text-white/55">Amount</p>
                    <p className="mt-1 font-mono tabular-nums text-[15px] font-semibold text-[#cdfa2e]">
                      {previewResult.pendingAction?.payload.amount
                        ? formatCurrency(Number(previewResult.pendingAction.payload.amount))
                        : 'Enter amount'}
                    </p>
                  </div>
                </div>
              </motion.div>
            </AnimatePresence>
          </RevealBlock>

          <div className="lg:col-span-5 flex flex-col gap-5">
            {CORE_PILLARS.map((item, idx) => (
              <RevealBlock
                key={item.index}
                delay={0.05 * (idx + 1)}
                className="flex-1 squircle-lg bg-white border border-[#dfe6ec] p-7 sm:p-8 flex flex-col justify-between gap-6"
              >
                <span className="font-mono tabular-nums text-[13px] text-[#60717d]">
                  {item.index}
                </span>
                <div>
                  <h3 className="font-display text-[21px] font-semibold text-[#101b22] tracking-[-0.02em] leading-[1.2]">
                    {item.title}
                  </h3>
                  <p className="mt-2.5 text-[14.5px] leading-[1.65] text-[#4d5f6b]">{item.body}</p>
                </div>
              </RevealBlock>
            ))}
          </div>
        </div>
      </section>

      {/* Band 2: Editorial Stockroom Split with Numbered Index */}
      <section className="px-6 sm:px-10 lg:px-14 py-10 sm:py-14">
        <div className="mx-auto max-w-[1260px] grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 items-stretch">
          <RevealBlock className="lg:col-span-6 min-h-[300px] lg:min-h-[420px] squircle-xl overflow-hidden border border-[#dfe6ec] bg-[#e9eef2]">
            {!stockImgFailed ? (
              <img
                src="/src/assets/images/capabilities_header_bleed_1797703635869.jpg"
                alt="Organized independent grocery stockroom with kraft cartons and labeled glass jars"
                referrerPolicy="no-referrer"
                onError={() => setStockImgFailed(true)}
                className="w-full h-full object-cover object-center"
              />
            ) : (
              <div className="w-full h-full flex items-center justify-center p-8 text-[#4d5f6b] text-[14px]">
                Organized stockroom shelving
              </div>
            )}
          </RevealBlock>

          <RevealBlock delay={0.06} className="lg:col-span-6 flex flex-col justify-center">
            <p className="text-[13px] font-medium text-[#60717d]">Around the counter</p>
            <h2
              className="mt-2 font-display text-[26px] sm:text-[32px] font-semibold text-[#101b22] tracking-[-0.025em] leading-[1.14]"
              style={{ textWrap: 'balance' }}
            >
              Keep shelves, regulars, and commands organized in one place
            </h2>

            <div className="mt-8 divide-y divide-[#dfe6ec] border-y border-[#dfe6ec]">
              {WORKSPACE_INDEX.map((row) => (
                <div key={row.index} className="py-5 flex gap-5">
                  <span className="font-mono tabular-nums text-[12.5px] text-[#60717d] pt-1 shrink-0">
                    {row.index}
                  </span>
                  <div>
                    <h3 className="font-display text-[17px] font-semibold text-[#101b22] tracking-[-0.015em]">
                      {row.title}
                    </h3>
                    <p className="mt-1.5 text-[14px] leading-[1.6] text-[#4d5f6b]">{row.body}</p>
                  </div>
                </div>
              ))}
            </div>
          </RevealBlock>
        </div>
      </section>

      {/* Band 3: View-Only Tabbed Command Reference */}
      <section className="px-6 sm:px-10 lg:px-14 pt-8 pb-20">
        <div className="mx-auto max-w-[1260px]">
          <RevealBlock className="bg-white border border-[#dfe6ec] squircle-xl p-6 sm:p-10">
            <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-6 pb-7 border-b border-[#e6edf2]">
              <div>
                <p className="text-[13px] font-medium text-[#60717d]">Example phrases</p>
                <h2 className="mt-2 font-display text-[24px] sm:text-[28px] font-semibold text-[#101b22] tracking-[-0.025em]">
                  Speak naturally — start with &ldquo;Aastra&rdquo;
                </h2>
              </div>

              <div
                role="tablist"
                aria-label="Command categories"
                className="flex flex-wrap gap-1.5 p-1 bg-[#f2f5f7] squircle-btn"
              >
                {EXAMPLE_GROUPS.map((grp) => {
                  const active = selectedGroup === grp;
                  return (
                    <button
                      key={grp}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      onClick={() => setSelectedGroup(grp)}
                      className={`relative px-3 py-1.5 squircle-btn text-[12.5px] font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                        active ? 'text-white' : 'text-[#526370] hover:text-[#101b22]'
                      }`}
                    >
                      {active && (
                        <motion.span
                          layoutId="cap-bench-tab"
                          transition={{ duration: 0.2, ease: EASE_SMOOTH }}
                          className="absolute inset-0 bg-[#101b22] squircle-btn"
                        />
                      )}
                      <span className="relative z-10">{grp}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="divide-y divide-[#edf2f6]">
              {examples.map((item) => (
                <motion.div
                  key={item.id}
                  initial={{ opacity: 0, y: 4 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.18, ease: EASE_SMOOTH }}
                  className="py-5 flex flex-col sm:flex-row sm:items-baseline justify-between gap-2 sm:gap-6"
                >
                  <div className="max-w-[780px]">
                    <p className="font-display text-[16px] font-semibold text-[#101b22] leading-[1.35]">
                      &ldquo;{item.phrase}&rdquo;
                    </p>
                    <p className="mt-1 text-[13.5px] leading-[1.55] text-[#526370]">
                      {item.description}
                    </p>
                  </div>
                  <span className="text-[13px] font-medium text-[#101b22] whitespace-nowrap shrink-0">
                    {item.resultCategory}
                  </span>
                </motion.div>
              ))}
            </div>
          </RevealBlock>
        </div>
      </section>
    </div>
  );
}
