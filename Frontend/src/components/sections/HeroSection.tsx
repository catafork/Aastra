import { useState } from 'react';
import { motion } from 'framer-motion';
import {
  ArrowDownLeft,
  ArrowUpRight,
  BookOpen,
  Mic,
  Package,
  Receipt,
  RotateCcw,
} from 'lucide-react';
import { SiteHeader } from '../layout/SiteHeader';
import { SplitLimeButton } from '../common/SplitLimeButton';
import { EASE_SMOOTH } from '../common/MotionPrimitives';
import type { PageId } from '../../types';

export const HERO_BACKDROP_IMAGE = '/assets/aistudio/aastra_hero_hub_1797681711836_623f468d.jpg';
const VOICE_MODULE_IMAGE = '/assets/aistudio/aastra_voice_module_1797681712263_55aef00e.jpg';

interface HeroSectionProps {
  onNavigate: (page: PageId) => void;
}

const LEDGER_ITEMS = [
  { label: 'Sales', icon: ArrowDownLeft },
  { label: 'Sales Returns', icon: RotateCcw },
  { label: 'Purchases', icon: ArrowUpRight },
  { label: 'Purchase Returns', icon: Receipt },
  { label: 'Expenses', icon: BookOpen },
  { label: 'Stock', icon: Package },
];

export function HeroSection({ onNavigate }: HeroSectionProps) {
  const [heroImgFailed, setHeroImgFailed] = useState(false);
  const [moduleImgFailed, setModuleImgFailed] = useState(false);

  return (
    <section id="home" className="relative w-full">
      {/* Full-screen edge-to-edge hero canvas */}
      <div className="relative w-full min-h-[calc(100vh-76px)] min-h-[660px] flex flex-col justify-between bg-[#4d6f89] overflow-hidden">
        {!heroImgFailed ? (
          <motion.img
            src={HERO_BACKDROP_IMAGE}
            alt="AASTRA matte-white and brushed-aluminum desktop voice console against a calm slate-blue sky"
            referrerPolicy="no-referrer"
            onError={() => setHeroImgFailed(true)}
            initial={{ scale: 1.04, opacity: 0.92 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={{ duration: 1.0, ease: EASE_SMOOTH }}
            className="absolute inset-0 w-full h-full object-cover object-[82%_32%] sm:object-[68%_42%] select-none"
          />
        ) : (
          <div
            aria-hidden="true"
            className="absolute inset-0 bg-[radial-gradient(circle_at_76%_42%,#a7c0d2_0%,#5c7f9b_42%,#243846_100%)]"
          />
        )}

        {/* Contrast scrims */}
        <div aria-hidden="true" className="absolute inset-0 bg-[#0d1216]/45 md:bg-transparent" />
        <div
          aria-hidden="true"
          className="absolute inset-0 bg-[linear-gradient(95deg,rgba(12,14,17,0.78)_0%,rgba(16,20,24,0.48)_48%,rgba(16,20,24,0.12)_78%,rgba(12,14,17,0.16)_100%)]"
        />
        <div
          aria-hidden="true"
          className="absolute inset-x-0 bottom-0 h-[44%] bg-gradient-to-t from-[#0c0c0e]/85 via-[#0c0c0e]/24 to-transparent"
        />

        {/* Top Navigation */}
        <SiteHeader activePage="home" onNavigate={onNavigate} variant="overlay" />

        {/* Main Hero Body */}
        <div className="relative z-10 mx-auto w-full max-w-[1380px] flex-1 flex flex-col justify-between px-6 sm:px-10 lg:px-14 pt-12 sm:pt-16 lg:pt-20 pb-10 sm:pb-12 gap-12">
          <div className="max-w-[660px]">
            <motion.h1
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55, delay: 0.05, ease: EASE_SMOOTH }}
              className="font-display font-medium text-white tracking-[-0.03em] leading-[1.06] text-[clamp(2.5rem,5vw,4.5rem)]"
              style={{ textWrap: 'balance' }}
            >
              Your ledger, kept by voice.
            </motion.h1>
            <motion.p
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55, delay: 0.16, ease: EASE_SMOOTH }}
              className="mt-5 max-w-[500px] text-[15px] sm:text-[18px] leading-[1.6] text-white/88 font-normal"
            >
              Record sales, returns, purchases, expenses, and stock in one quiet workspace—speak
              naturally or enter them by hand.
            </motion.p>
            <motion.div
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5, delay: 0.27, ease: EASE_SMOOTH }}
              className="mt-8"
            >
              <SplitLimeButton
                label="Get Started"
                onClick={() => onNavigate('login')}
                ariaLabel="Log in or create your business account"
              />
            </motion.div>
          </div>

          {/* Bottom Row */}
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, delay: 0.34, ease: EASE_SMOOTH }}
            className="flex flex-col sm:flex-row sm:items-end justify-between gap-6"
          >
            <p className="text-[13px] sm:text-[14px] leading-[1.45] text-white/90 max-w-[280px]">
              Simple username and password login for your business ledger.
            </p>

            <motion.button
              type="button"
              whileHover={{ y: -3 }}
              whileTap={{ scale: 0.99 }}
              transition={{ duration: 0.18, ease: EASE_SMOOTH }}
              onClick={() => onNavigate('login')}
              className="group text-left flex items-center gap-3.5 p-2.5 pr-5 rounded-2xl bg-white shadow-[0_14px_34px_-18px_rgba(0,0,0,0.45)] border border-white/80 dark:border-[#2a2a30] max-w-[330px] w-full sm:w-auto cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/40"
            >
              <div className="w-[88px] h-[68px] rounded-xl overflow-hidden bg-[#dce9f2] shrink-0">
                {!moduleImgFailed ? (
                  <img
                    src={VOICE_MODULE_IMAGE}
                    alt="Minimalist matte-white desktop voice module"
                    referrerPolicy="no-referrer"
                    onError={() => setModuleImgFailed(true)}
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <div className="w-full h-full flex items-center justify-center text-[#36546a]">
                    <Mic className="w-6 h-6" />
                  </div>
                )}
              </div>
              <div className="min-w-0">
                <p className="font-display text-[14px] font-semibold text-[#101b22] leading-[1.28]">
                  Voice-First Ledger
                </p>
                <p className="mt-1 text-[12px] leading-[1.4] text-[#4d5f6b]">
                  Every spoken entry pauses for your review before saving.
                </p>
              </div>
            </motion.button>
          </motion.div>
        </div>
      </div>

      {/* Bottom Ledger Coverage Strip */}
      <div className="w-full bg-white border-b border-[#e5ecf1] px-6 sm:px-10 lg:px-14 py-6">
        <div className="mx-auto max-w-[1380px] grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-y-4 gap-x-6 items-center">
          {LEDGER_ITEMS.map(({ label, icon: Icon }) => (
            <div
              key={label}
              className="flex items-center justify-center gap-2 text-[#5c6d78] select-none"
            >
              <Icon className="w-[18px] h-[18px] stroke-[1.7] shrink-0 text-[#72828d]" />
              <span className="font-display text-[14px] sm:text-[15px] font-semibold tracking-[-0.015em] whitespace-nowrap">
                {label}
              </span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
