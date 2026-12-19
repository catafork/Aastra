import { useState } from 'react';
import { motion } from 'framer-motion';
import {
  BookOpen,
  Mic,
  Package,
  RotateCcw,
  Star,
  Terminal,
} from 'lucide-react';
import { COMMAND_GUIDE } from '../utils/aastraEngine';
import { EASE_SMOOTH, RevealBlock } from './MotionPrimitives';
import { SplitLimeButton } from './SplitLimeButton';
import type { PageId } from './SiteHeader';

interface CapabilitiesPageProps {
  workspace?: unknown;
  onNavigate: (page: PageId) => void;
}

const CAPABILITY_CARDS = [
  {
    icon: Mic,
    num: '01',
    title: 'Voice-Activated Ledger',
    body: 'Say "Aastra" followed by any sale, return, purchase, or expense. AASTRA types what it hears live on screen so you always verify every word.',
    accent: 'bg-[#101b22] text-white',
    iconClass: 'bg-[#cdfa2e] text-[#0e1710]',
    bodyClass: 'text-white/78',
    numClass: 'text-[#cdfa2e]',
  },
  {
    icon: BookOpen,
    num: '02',
    title: 'Complete Accounting',
    body: 'Track Sales, Sales Returns, Purchases, Purchase Returns, Expenses, and Other Income together with live Net Sales and Gross Profit totals.',
    accent: 'bg-white text-[#101b22] border border-[#dfe6ec]',
    iconClass: 'bg-[#f0f4f7] text-[#101b22]',
    bodyClass: 'text-[#4d5f6b]',
    numClass: 'text-[#60717d]',
  },
  {
    icon: Star,
    num: '03',
    title: 'Favorite Customers & Retailers',
    body: 'Star repeat buyers and regular suppliers as Favorites so the people who trade with you most stay at the top of your records.',
    accent: 'bg-white text-[#101b22] border border-[#dfe6ec]',
    iconClass: 'bg-[#eef6d4] text-[#415308]',
    bodyClass: 'text-[#4d5f6b]',
    numClass: 'text-[#60717d]',
  },
  {
    icon: RotateCcw,
    num: '04',
    title: 'Instant Returns Tracking',
    body: 'Log customer refunds or supplier debit notes in plain English without confusing spreadsheets — balances adjust automatically.',
    accent: 'bg-white text-[#101b22] border border-[#dfe6ec]',
    iconClass: 'bg-[#fdf1e8] text-[#9a4a12]',
    bodyClass: 'text-[#4d5f6b]',
    numClass: 'text-[#60717d]',
  },
  {
    icon: Package,
    num: '05',
    title: 'Live Stock Alerts',
    body: 'Spot low-shelf items before a rush, adjust counts directly, and let voice sales deduct stock when items match your catalog.',
    accent: 'bg-white text-[#101b22] border border-[#dfe6ec]',
    iconClass: 'bg-[#eaf0f5] text-[#2f4b61]',
    bodyClass: 'text-[#4d5f6b]',
    numClass: 'text-[#60717d]',
  },
  {
    icon: Terminal,
    num: '06',
    title: 'Built-In Commands Guide',
    body: 'Every supported spoken command lives inside the Workspace Commands tab so you and your staff can read, copy, or try phrases anytime.',
    accent: 'aastra-rail-gradient text-white',
    iconClass: 'bg-white/15 text-[#cdfa2e]',
    bodyClass: 'text-white/80',
    numClass: 'text-[#cdfa2e]',
  },
];

const EXAMPLE_GROUPS = ['Sales', 'Returns', 'Purchases', 'Favorites'] as const;

export function CapabilitiesPage({ onNavigate }: CapabilitiesPageProps) {
  const [selectedGroup, setSelectedGroup] = useState<(typeof EXAMPLE_GROUPS)[number]>('Sales');
  const examples = COMMAND_GUIDE.filter((c) => c.group === selectedGroup);

  return (
    <div className="bg-[#f4f7f9] min-h-[calc(100vh-76px)]">
      {/* Header Band */}
      <section className="bg-white border-b border-[#e5ecf1] px-6 sm:px-10 lg:px-14 py-16 sm:py-20">
        <div className="mx-auto max-w-[1260px] flex flex-col lg:flex-row lg:items-end justify-between gap-8">
          <motion.div
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45, ease: EASE_SMOOTH }}
            className="max-w-2xl"
          >
            <p className="text-[12px] font-medium uppercase tracking-[0.08em] text-[#60717d] mb-3">
              Capabilities
            </p>
            <h1
              className="font-display font-semibold text-[#101b22] tracking-[-0.03em] leading-[1.08] text-[clamp(2.1rem,3.9vw,3.3rem)]"
              style={{ textWrap: 'balance' }}
            >
              Built for speaking your ledger, cleanly organized
            </h1>
            <p className="mt-4 text-[16px] leading-[1.6] text-[#4d5f6b] max-w-xl">
              No cluttered screens or extra apps — just voice-first ledger entry, returns tracking,
              favorite buyers and suppliers, and stock alerts.
            </p>
          </motion.div>

          <SplitLimeButton
            label="Log In"
            onClick={() => onNavigate('login')}
            className="focus-visible:ring-offset-white shrink-0"
          />
        </div>
      </section>

      {/* Clean Squircle Bento Grid */}
      <section className="px-6 sm:px-10 lg:px-14 py-14 sm:py-18">
        <div className="mx-auto max-w-[1260px] grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {CAPABILITY_CARDS.map(({ icon: Icon, num, title, body, accent, iconClass, bodyClass, numClass }, idx) => (
            <motion.article
              key={num}
              initial={{ opacity: 0, y: 16 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.15 }}
              transition={{ duration: 0.42, delay: idx * 0.05, ease: EASE_SMOOTH }}
              whileHover={{ y: -4 }}
              className={`squircle-lg p-7 flex flex-col justify-between gap-6 shadow-[0_12px_32px_-24px_rgba(16,27,34,0.2)] transition-shadow hover:shadow-[0_20px_44px_-22px_rgba(16,27,34,0.25)] ${accent}`}
            >
              <div className="flex items-start justify-between gap-4">
                <div className={`w-11 h-11 squircle-sm flex items-center justify-center shrink-0 ${iconClass}`}>
                  <Icon className="w-5 h-5 stroke-[2]" />
                </div>
                <span className={`font-mono text-[12px] font-medium ${numClass}`}>{num}</span>
              </div>
              <div>
                <h2 className="font-display text-[20px] font-semibold tracking-[-0.02em] leading-[1.2]">
                  {title}
                </h2>
                <p className={`mt-2.5 text-[14.5px] leading-[1.6] ${bodyClass}`}>{body}</p>
              </div>
            </motion.article>
          ))}
        </div>
      </section>

      {/* Interactive Spoken Commands Preview */}
      <section className="px-6 sm:px-10 lg:px-14 pb-20">
        <div className="mx-auto max-w-[1260px]">
          <RevealBlock className="bg-white border border-[#dfe6ec] squircle-xl p-7 sm:p-10 shadow-[0_16px_44px_-30px_rgba(16,27,34,0.18)]">
            <div className="flex flex-col md:flex-row md:items-end justify-between gap-6 mb-8">
              <div>
                <p className="text-[12px] font-medium uppercase tracking-[0.08em] text-[#60717d]">
                  Voice preview
                </p>
                <h2 className="mt-2 font-display text-[26px] sm:text-[30px] font-semibold text-[#101b22] tracking-[-0.025em]">
                  Speak naturally — start with &ldquo;Aastra&rdquo;
                </h2>
              </div>

              <div className="inline-flex flex-wrap gap-1.5 p-1 bg-[#f2f5f7] squircle-btn">
                {EXAMPLE_GROUPS.map((grp) => {
                  const active = selectedGroup === grp;
                  return (
                    <button
                      key={grp}
                      type="button"
                      onClick={() => setSelectedGroup(grp)}
                      className={`relative px-4 py-2 squircle-btn text-[13px] font-medium transition-colors cursor-pointer ${
                        active ? 'text-white' : 'text-[#526370] hover:text-[#101b22]'
                      }`}
                    >
                      {active && (
                        <motion.span
                          layoutId="cap-example-pill"
                          transition={{ duration: 0.22, ease: EASE_SMOOTH }}
                          className="absolute inset-0 bg-[#101b22] squircle-btn"
                        />
                      )}
                      <span className="relative z-10">{grp}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {examples.map((item) => (
                <motion.div
                  key={item.id}
                  layout
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.24, ease: EASE_SMOOTH }}
                  className="p-5 squircle-md bg-[#f6f8fa] border border-[#e6edf2] flex flex-col justify-between gap-3"
                >
                  <p className="font-display text-[15.5px] font-semibold text-[#101b22] leading-[1.35]">
                    &ldquo;{item.phrase}&rdquo;
                  </p>
                  <p className="text-[13px] leading-[1.55] text-[#526370]">{item.description}</p>
                  <span className="self-start px-2.5 py-1 squircle-btn bg-white border border-[#dfe6ec] text-[11.5px] font-medium text-[#101b22]">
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
