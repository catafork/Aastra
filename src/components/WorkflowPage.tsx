import { useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Check, Mic, ShieldCheck, Sparkles } from 'lucide-react';
import { EASE_SMOOTH, RevealBlock } from './MotionPrimitives';
import { SplitLimeButton } from './SplitLimeButton';
import type { PageId } from './SiteHeader';

interface WorkflowPageProps {
  onNavigate: (page: PageId) => void;
}

const WORKFLOW_STAGES = [
  {
    id: 'stage-1',
    number: '01',
    icon: Mic,
    title: 'Turn on AASTRA & speak',
    summary:
      'Tap Enable AASTRA to expand your voice panel and say a command starting with "Aastra".',
    detail:
      'Every word you speak is typed live in the transcript box inside the panel so you can immediately verify names, quantities, and numbers before AASTRA prepares the entry.',
    examplePrompt: '“Aastra Ram bought 3 packets of biscuits from us”',
    outcome: 'Live text appears as you speak and matches Ram, 3 packets, and Biscuits automatically.',
  },
  {
    id: 'stage-2',
    number: '02',
    icon: ShieldCheck,
    title: 'Review & approve before saving',
    summary:
      'AASTRA pauses with a clear summary card — nothing enters your ledger until you tap Approve.',
    detail:
      'If a product price isn’t in your stock yet, you can enter or adjust the exact amount right inside the card. Returns, purchases, and expenses all follow the same simple check.',
    examplePrompt: '“Aastra paid 2400 for electricity bill”',
    outcome: 'Shows category, description, and ₹2,400 total before waiting for your approval click.',
  },
  {
    id: 'stage-3',
    number: '03',
    icon: Sparkles,
    title: 'Ledger, stock & favorites update together',
    summary:
      'Once approved, your master ledger, totals, stock counts, and Favorite Parties all stay in sync.',
    detail:
      'Named customers and retailers are automatically linked in your Parties tab, where you can star repeat buyers or suppliers as Favorites in one click.',
    examplePrompt: '“Aastra mark Ram as favorite”',
    outcome: 'Updates Ram with a Favorite star and keeps net sales, returns, and profit live.',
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
    usual: 'Scroll through old bills to see who buys or supplies most',
    aastra: 'Star Favorite Customers & Retailers with automatic totals',
  },
  {
    task: 'Check what AASTRA heard',
    usual: 'Blind voice commands that risk silent typos',
    aastra: 'Live transcript types every word clearly before saving',
  },
];

export function WorkflowPage({ onNavigate }: WorkflowPageProps) {
  const [activeStageId, setActiveStageId] = useState('stage-1');
  const activeStage =
    WORKFLOW_STAGES.find((stage) => stage.id === activeStageId) ?? WORKFLOW_STAGES[0];
  const ActiveIcon = activeStage.icon;

  return (
    <div className="bg-[#f4f7f9] min-h-[calc(100vh-76px)]">
      {/* Intro */}
      <section className="bg-white border-b border-[#e5ecf1] px-6 sm:px-10 lg:px-14 py-16 sm:py-20">
        <div className="mx-auto max-w-[1260px] flex flex-col lg:flex-row lg:items-end justify-between gap-8">
          <motion.div
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45, ease: EASE_SMOOTH }}
            className="max-w-2xl"
          >
            <p className="text-[12px] font-medium uppercase tracking-[0.08em] text-[#60717d] mb-3">
              Workflow
            </p>
            <h1
              className="font-display font-semibold text-[#101b22] tracking-[-0.03em] leading-[1.08] text-[clamp(2.1rem,3.9vw,3.3rem)]"
              style={{ textWrap: 'balance' }}
            >
              Three clear steps from voice to saved ledger
            </h1>
            <p className="mt-4 text-[16px] leading-[1.6] text-[#4d5f6b]">
              Speak naturally, watch it type in real time, and confirm before anything is written to
              your business books.
            </p>
          </motion.div>

          <SplitLimeButton
            label="Get Started"
            onClick={() => onNavigate('login')}
            className="focus-visible:ring-offset-white shrink-0"
          />
        </div>
      </section>

      {/* Interactive 3-Step Apple Squircle Switcher */}
      <section className="px-6 sm:px-10 lg:px-14 py-14 sm:py-18">
        <div className="mx-auto max-w-[1260px] grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
          <div className="lg:col-span-5 flex flex-col gap-3.5">
            {WORKFLOW_STAGES.map((stage) => {
              const isSelected = stage.id === activeStageId;
              const Icon = stage.icon;
              return (
                <motion.button
                  key={stage.id}
                  type="button"
                  whileHover={{ x: 4 }}
                  whileTap={{ scale: 0.99 }}
                  transition={{ duration: 0.16, ease: EASE_SMOOTH }}
                  onClick={() => setActiveStageId(stage.id)}
                  className={`text-left p-6 squircle-lg border transition-all cursor-pointer ${
                    isSelected
                      ? 'bg-[#101b22] text-white border-[#101b22] shadow-[0_18px_40px_-20px_rgba(16,27,34,0.45)]'
                      : 'bg-white text-[#101b22] border-[#dfe6ec] hover:border-[#b7c5d0]'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span
                      className={`font-mono text-[12px] font-medium ${
                        isSelected ? 'text-[#cdfa2e]' : 'text-[#60717d]'
                      }`}
                    >
                      STEP {stage.number}
                    </span>
                    <Icon
                      className={`w-4 h-4 ${isSelected ? 'text-[#cdfa2e]' : 'text-[#60717d]'}`}
                    />
                  </div>
                  <h2 className="mt-2.5 font-display text-[19px] font-semibold tracking-[-0.015em]">
                    {stage.title}
                  </h2>
                  <p
                    className={`mt-1.5 text-[14px] leading-[1.55] ${
                      isSelected ? 'text-white/75' : 'text-[#526370]'
                    }`}
                  >
                    {stage.summary}
                  </p>
                </motion.button>
              );
            })}
          </div>

          <div className="lg:col-span-7 squircle-xl bg-white border border-[#dfe6ec] p-7 sm:p-10 shadow-[0_18px_44px_-28px_rgba(16,27,34,0.16)] flex flex-col justify-center">
            <AnimatePresence mode="wait">
              <motion.div
                key={activeStage.id}
                initial={{ opacity: 0, y: 12, scale: 0.99 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: -8, scale: 0.99 }}
                transition={{ duration: 0.25, ease: EASE_SMOOTH }}
              >
                <div className="w-12 h-12 squircle-md bg-[#eef6d4] text-[#415308] flex items-center justify-center mb-5">
                  <ActiveIcon className="w-6 h-6 stroke-[2]" />
                </div>
                <p className="font-mono text-[12px] uppercase tracking-[0.06em] text-[#60717d]">
                  Step {activeStage.number}
                </p>
                <h3 className="mt-1.5 font-display text-[26px] sm:text-[30px] font-semibold text-[#101b22] tracking-[-0.025em]">
                  {activeStage.title}
                </h3>
                <p className="mt-3 text-[16px] leading-[1.65] text-[#4d5f6b]">
                  {activeStage.detail}
                </p>

                <div className="mt-7 pt-6 border-t border-[#ebf0f4] space-y-4">
                  <div className="p-4 squircle-md bg-[#101b22] text-white">
                    <p className="text-[11.5px] uppercase tracking-[0.06em] text-[#cdfa2e]">
                      Say out loud
                    </p>
                    <p className="mt-1.5 font-display text-[17px] font-medium">
                      {activeStage.examplePrompt}
                    </p>
                  </div>
                  <div className="flex items-start gap-2.5 text-[14px] text-[#101b22] bg-[#eff8f2] border border-[#cde3d5] squircle-md p-4">
                    <Check className="w-4 h-4 text-[#1c5e3a] shrink-0 mt-0.5 stroke-[2.5]" />
                    <span>{activeStage.outcome}</span>
                  </div>
                </div>
              </motion.div>
            </AnimatePresence>
          </div>
        </div>
      </section>

      {/* Clean Comparison Table */}
      <section className="px-6 sm:px-10 lg:px-14 pb-20">
        <div className="mx-auto max-w-[1260px]">
          <RevealBlock className="max-w-2xl mb-8">
            <p className="text-[12px] font-medium uppercase tracking-[0.08em] text-[#60717d]">
              Before &amp; after
            </p>
            <h2 className="mt-2 font-display font-semibold text-[#101b22] tracking-[-0.025em] leading-[1.15] text-[clamp(1.75rem,2.8vw,2.3rem)]">
              Why business owners switch to voice-led bookkeeping
            </h2>
          </RevealBlock>

          <RevealBlock delay={0.06}>
            <div className="squircle-xl bg-white border border-[#dfe6ec] overflow-x-auto shadow-[0_14px_38px_-28px_rgba(16,27,34,0.16)]">
              <table className="w-full text-left border-collapse min-w-[620px]">
                <thead>
                  <tr className="border-b border-[#e5ecf1] bg-[#fafcfd] text-[12.5px] font-semibold text-[#60717d]">
                    <th className="py-4 px-6 w-[28%]">Daily task</th>
                    <th className="py-4 px-6 w-[36%]">Without AASTRA</th>
                    <th className="py-4 px-6 w-[36%] text-[#101b22]">With AASTRA</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#edf2f6] text-[14px]">
                  {COMPARISON_ROWS.map((row) => (
                    <tr key={row.task} className="hover:bg-[#f9fbfc] transition-colors">
                      <td className="py-4 px-6 font-semibold text-[#101b22]">{row.task}</td>
                      <td className="py-4 px-6 text-[#60717d]">{row.usual}</td>
                      <td className="py-4 px-6 font-medium text-[#101b22]">{row.aastra}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </RevealBlock>
        </div>
      </section>
    </div>
  );
}
