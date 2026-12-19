import { useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Check, CheckCircle2, Mic, ShieldCheck } from 'lucide-react';
import { EASE_SMOOTH, RevealBlock } from '../components/common/MotionPrimitives';
import { PageHeroHeader } from '../components/layout/PageHeroHeader';
import type { PageId } from '../types';

interface WorkflowPageProps {
  onNavigate: (page: PageId) => void;
}

const WORKFLOW_HEADER_IMAGE =
  '/src/assets/images/workflow_header_bleed_1797703638297.jpg';

const WORKFLOW_STAGES = [
  {
    id: 'stage-1',
    number: '01',
    shortLabel: 'Speak naturally',
    icon: Mic,
    title: 'Turn on AASTRA & speak',
    detail:
      'Tap Enable AASTRA to open the voice panel and start a sentence with "Aastra". Every word types live into the box on screen so you spot mistakes before preparing the entry.',
    prompt: 'Aastra Ram bought 3 packets of biscuits from us',
    cardTitle: 'Live transcript',
    cardStatus: 'Step 01 preview',
    fields: [
      { label: 'Matched party', value: 'Ram (Customer)' },
      { label: 'Item detected', value: '3 × Biscuits' },
      { label: 'Suggested category', value: 'Sale' },
    ],
    outcome: 'Live words appear immediately as you speak — nothing is saved yet.',
  },
  {
    id: 'stage-2',
    number: '02',
    shortLabel: 'Check & approve',
    icon: ShieldCheck,
    title: 'Review & approve before saving',
    detail:
      'AASTRA pauses with a clear summary card. Adjust the amount, confirm the customer or supplier name, and save only when every line looks right.',
    prompt: 'Aastra paid 2400 for electricity bill',
    cardTitle: 'Confirmation card',
    cardStatus: 'Step 02 preview',
    fields: [
      { label: 'Category', value: 'Expense' },
      { label: 'Description', value: 'Electricity bill' },
      { label: 'Total amount', value: '₹2,400', mono: true },
    ],
    outcome: 'Waits for your explicit Approve tap inside the workspace before saving.',
  },
  {
    id: 'stage-3',
    number: '03',
    shortLabel: 'Sync everything',
    icon: CheckCircle2,
    title: 'Ledger, stock & favorites update together',
    detail:
      'The moment you approve, totals recalculate across all six ledger categories, linked stock counts adjust, and repeat customers stay pinned inside Parties.',
    prompt: 'Aastra mark Ram as favorite',
    cardTitle: 'Synced records',
    cardStatus: 'Step 03 preview',
    fields: [
      { label: 'Master ledger', value: 'Entry recorded' },
      { label: 'Stock count', value: 'Auto-adjusted' },
      { label: 'Parties directory', value: 'Ram starred' },
    ],
    outcome: 'Gross sales, returns, stock alerts, and favorites all stay aligned.',
  },
];

const DESK_CHECKPOINTS = [
  {
    index: '01',
    text: 'Printed supplier bills and hand-spoken counter sales land in the same clean ledger.',
  },
  {
    index: '02',
    text: 'Every pending draft shows its category, party, and rupee total before you confirm.',
  },
  {
    index: '03',
    text: 'Cancel any draft in one click with zero partial edits left behind.',
  },
];

const COMPARISON_ROWS = [
  {
    task: 'Log a customer sale',
    usual: 'Open a notebook or billing app and type every field',
    aastra: 'Say "Aastra Ram bought 3 packets of biscuits" and approve',
  },
  {
    task: 'Track returns & expenses',
    usual: 'Mix refunds into daily sales and lose true profit',
    aastra: 'Separate Sales Return, Purchase Return, and Expense totals',
  },
  {
    task: 'Remember best buyers & suppliers',
    usual: 'Scroll through old bills to see who trades most',
    aastra: 'Star Favorite Customers & Retailers with automatic totals',
  },
  {
    task: 'Check what was heard',
    usual: 'Blind voice commands that risk silent typos',
    aastra: 'Live transcript types every word clearly before saving',
  },
];

export function WorkflowPage({ onNavigate }: WorkflowPageProps) {
  const [activeIndex, setActiveIndex] = useState(0);
  const [invoiceImgFailed, setInvoiceImgFailed] = useState(false);

  const activeStage = WORKFLOW_STAGES[activeIndex];
  const ActiveIcon = activeStage.icon;

  return (
    <div className="bg-white min-h-screen">
      {/* Unique Honed-Slate Desk Voice Hub Header */}
      <PageHeroHeader
        activePage="workflow"
        onNavigate={onNavigate}
        imageSrc={WORKFLOW_HEADER_IMAGE}
        imageAlt="Matte-white cylindrical voice hub next to blank linen ledger sheets and a matte black pen on a dark slate desk"
        objectPositionClassName="object-[72%_center]"
        scrimClassName="bg-[linear-gradient(95deg,rgba(10,12,13,0.88)_0%,rgba(14,16,18,0.52)_46%,rgba(14,16,18,0.12)_76%,rgba(10,12,13,0.18)_100%)]"
        fallbackClassName="bg-[radial-gradient(circle_at_76%_42%,#4c4d49_0%,#222321_50%,#0e0f0e_100%)]"
        eyebrow="Workflow"
        title="Three clear steps from voice to saved ledger"
        description="Speak naturally, inspect every word on screen, and approve each entry before it enters your business books."
        ctaLabel="Get started"
        onCtaClick={() => onNavigate('login')}
      />

      {/* Band 1: Horizontal Tab Stepper + View-Only Preview Card */}
      <section className="px-6 sm:px-10 lg:px-14 py-14 sm:py-20 bg-[#f4f7f9]">
        <div className="mx-auto max-w-[1260px]">
          <div
            role="tablist"
            aria-label="Workflow steps"
            className="grid grid-cols-1 md:grid-cols-3 border-b border-[#d5dee5] mb-10"
          >
            {WORKFLOW_STAGES.map((stage, idx) => {
              const isSelected = idx === activeIndex;
              return (
                <button
                  key={stage.id}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  onClick={() => setActiveIndex(idx)}
                  className="relative text-left py-4 pr-6 flex items-baseline gap-3 cursor-pointer transition-colors group"
                >
                  <span
                    className={`font-mono tabular-nums text-[12.5px] font-medium transition-colors ${
                      isSelected ? 'text-[#101b22]' : 'text-[#6b7a85] group-hover:text-[#101b22]'
                    }`}
                  >
                    {stage.number}
                  </span>
                  <span
                    className={`font-display text-[17px] font-semibold tracking-[-0.015em] transition-colors ${
                      isSelected ? 'text-[#101b22]' : 'text-[#60717d] group-hover:text-[#101b22]'
                    }`}
                  >
                    {stage.shortLabel}
                  </span>
                  {isSelected && (
                    <motion.span
                      layoutId="workflow-step-rule"
                      transition={{ duration: 0.25, ease: EASE_SMOOTH }}
                      className="absolute inset-x-0 -bottom-px h-[2.5px] bg-slate-ink dark:bg-[#cdfa2e]"
                    />
                  )}
                </button>
              );
            })}
          </div>

          <AnimatePresence mode="wait">
            <motion.div
              key={activeStage.id}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.22, ease: EASE_SMOOTH }}
              className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 items-center"
            >
              <div className="lg:col-span-6">
                <div className="w-11 h-11 squircle-md bg-[#eef6d4] text-[#415308] flex items-center justify-center mb-5">
                  <ActiveIcon className="w-5 h-5 stroke-[2]" />
                </div>
                <p className="font-mono tabular-nums text-[12.5px] text-[#60717d]">
                  Step {activeStage.number} of 03
                </p>
                <h2
                  className="mt-2 font-display text-[28px] sm:text-[34px] font-semibold text-[#101b22] tracking-[-0.025em] leading-[1.12]"
                  style={{ textWrap: 'balance' }}
                >
                  {activeStage.title}
                </h2>
                <p className="mt-4 text-[16px] leading-[1.68] text-[#4d5f6b] max-w-[540px]">
                  {activeStage.detail}
                </p>
              </div>

              <div className="lg:col-span-6">
                <div className="squircle-xl bg-white border border-[#dfe6ec] p-6 sm:p-8 shadow-[0_20px_50px_-30px_rgba(16,27,34,0.16)]">
                  <div className="flex items-center justify-between gap-4 pb-5 border-b border-[#e6edf2]">
                    <span className="font-display text-[15px] font-semibold text-[#101b22]">
                      {activeStage.cardTitle}
                    </span>
                    <span className="text-[12.5px] text-[#60717d]">{activeStage.cardStatus}</span>
                  </div>

                  <div className="mt-5 p-4 squircle-md bg-[#f4f7f9] text-[#101b22]">
                    <p className="text-[12px] text-[#60717d]">Heard command</p>
                    <p className="mt-1 font-display text-[16px] font-medium">
                      &ldquo;{activeStage.prompt}&rdquo;
                    </p>
                  </div>

                  <dl className="mt-5 divide-y divide-[#edf2f6]">
                    {activeStage.fields.map((field) => (
                      <div key={field.label} className="py-3 flex items-center justify-between gap-4">
                        <dt className="text-[13.5px] text-[#60717d]">{field.label}</dt>
                        <dd
                          className={`text-[14px] font-semibold text-[#101b22] ${
                            field.mono ? 'font-mono tabular-nums' : ''
                          }`}
                        >
                          {field.value}
                        </dd>
                      </div>
                    ))}
                  </dl>

                  <p className="mt-5 pt-5 border-t border-[#e6edf2] text-[13.5px] leading-[1.55] text-[#4d5f6b] flex items-start gap-2.5">
                    <Check className="w-4 h-4 text-[#1c5e3a] shrink-0 mt-0.5 stroke-[2.4]" />
                    <span>{activeStage.outcome}</span>
                  </p>
                </div>
              </div>
            </motion.div>
          </AnimatePresence>
        </div>
      </section>

      {/* Band 2: Full-Bleed Dark Contrast Architectural Band */}
      <section className="px-6 sm:px-10 lg:px-14 py-16 sm:py-22 bg-[#0e171d] dark:bg-[#111114] text-white">
        <div className="mx-auto max-w-[1260px] grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-center">
          <RevealBlock className="lg:col-span-6 squircle-xl overflow-hidden border border-white/12 bg-[#1b2933] aspect-[16/10]">
            {!invoiceImgFailed ? (
              <img
                src="/assets/aistudio/aastra_invoice_desk_1797681711379_08ef2c30.jpg"
                alt="Printed supplier invoice beside a silver laptop and espresso on a matte stone desk"
                referrerPolicy="no-referrer"
                onError={() => setInvoiceImgFailed(true)}
                className="w-full h-full object-cover object-center"
              />
            ) : (
              <div className="w-full h-full flex items-center justify-center p-8 text-white/60 text-[14px]">
                Invoice and desk ledger preview
              </div>
            )}
          </RevealBlock>

          <RevealBlock delay={0.06} className="lg:col-span-6">
            <p className="text-[13px] font-medium text-[#cdfa2e]">Zero silent edits</p>
            <h2
              className="mt-2 font-display text-[28px] sm:text-[34px] font-semibold tracking-[-0.025em] leading-[1.12] text-white"
              style={{ textWrap: 'balance' }}
            >
              From printed paper bill to clean ledger
            </h2>
            <div className="mt-7 divide-y divide-white/12 border-y border-white/12">
              {DESK_CHECKPOINTS.map((point) => (
                <div key={point.index} className="py-4 flex gap-5">
                  <span className="font-mono tabular-nums text-[12.5px] text-white/55 pt-0.5 shrink-0">
                    {point.index}
                  </span>
                  <p className="text-[15px] leading-[1.6] text-white/85">{point.text}</p>
                </div>
              ))}
            </div>
          </RevealBlock>
        </div>
      </section>

      {/* Band 3: Open Typographic Comparison Table */}
      <section className="px-6 sm:px-10 lg:px-14 py-16 sm:py-22 bg-white">
        <div className="mx-auto max-w-[1260px]">
          <RevealBlock className="max-w-2xl mb-10">
            <p className="text-[13px] font-medium text-[#60717d]">Before and after</p>
            <h2
              className="mt-2 font-display font-semibold text-[#101b22] tracking-[-0.025em] leading-[1.14] text-[clamp(1.75rem,2.9vw,2.4rem)]"
              style={{ textWrap: 'balance' }}
            >
              Why shop owners switch to voice-led bookkeeping
            </h2>
          </RevealBlock>

          <RevealBlock delay={0.05} className="overflow-x-auto">
            <table className="w-full text-left border-collapse min-w-[640px]">
              <thead>
                <tr className="border-b border-[#101b22]/15 text-[13px] font-semibold text-[#60717d]">
                  <th className="py-4 pr-6 w-[26%]">Daily task</th>
                  <th className="py-4 px-6 w-[37%]">Without AASTRA</th>
                  <th className="py-4 pl-6 w-[37%] text-[#101b22]">With AASTRA</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e5ecf1] text-[14.5px]">
                {COMPARISON_ROWS.map((row) => (
                  <tr key={row.task} className="hover:bg-[#f9fbfc] transition-colors">
                    <td className="py-5 pr-6 font-semibold text-[#101b22]">{row.task}</td>
                    <td className="py-5 px-6 text-[#60717d]">{row.usual}</td>
                    <td className="py-5 pl-6 font-medium text-[#101b22]">{row.aastra}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </RevealBlock>
        </div>
      </section>
    </div>
  );
}
