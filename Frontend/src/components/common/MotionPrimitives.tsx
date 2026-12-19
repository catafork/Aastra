import { motion } from 'framer-motion';
import type { ReactNode } from 'react';

export const EASE_SMOOTH = [0.16, 1, 0.3, 1] as const;

interface PageTransitionProps {
  children: ReactNode;
  pageKey: string;
}

export function PageTransition({ children, pageKey }: PageTransitionProps) {
  return (
    <motion.div
      key={pageKey}
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -8 }}
      transition={{ duration: 0.34, ease: EASE_SMOOTH }}
    >
      {children}
    </motion.div>
  );
}

interface RevealBlockProps {
  children: ReactNode;
  delay?: number;
  className?: string;
}

export function RevealBlock({ children, delay = 0, className = '' }: RevealBlockProps) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 18 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.15 }}
      transition={{ duration: 0.48, delay, ease: EASE_SMOOTH }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

interface VoiceBarsProps {
  active: boolean;
  dark?: boolean;
}

const BAR_HEIGHTS = [
  [0.35, 0.9, 0.45, 0.8, 0.35],
  [0.65, 0.35, 1, 0.45, 0.65],
  [0.45, 0.85, 0.35, 0.95, 0.45],
  [0.55, 0.4, 0.75, 0.3, 0.55],
];

export function VoiceBars({ active, dark = false }: VoiceBarsProps) {
  if (!active) return null;
  const colorClass = dark ? 'bg-[#cdfa2e]' : 'bg-[#101b22]';
  return (
    <span aria-hidden="true" className="inline-flex items-center gap-[3px] h-4 shrink-0">
      {BAR_HEIGHTS.map((keyframes, idx) => (
        <motion.span
          key={idx}
          className={`w-[2.5px] h-full rounded-full origin-center ${colorClass}`}
          animate={{ scaleY: keyframes }}
          transition={{
            duration: 0.78 + idx * 0.11,
            repeat: Infinity,
            ease: 'easeInOut',
          }}
        />
      ))}
    </span>
  );
}
