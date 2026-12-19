import { useState, type ReactNode } from 'react';
import { motion } from 'framer-motion';
import { SiteHeader } from './SiteHeader';
import { SplitLimeButton } from '../common/SplitLimeButton';
import { EASE_SMOOTH } from '../common/MotionPrimitives';
import type { PageId } from '../../types';

interface PageHeroHeaderProps {
  activePage: PageId;
  onNavigate: (page: PageId) => void;
  imageSrc: string;
  imageAlt: string;
  objectPositionClassName?: string;
  scrimClassName?: string;
  fallbackClassName?: string;
  minHeightClassName?: string;
  eyebrow: string;
  title: string;
  description: string;
  ctaLabel?: string;
  onCtaClick?: () => void;
  rightSlot?: ReactNode;
  children?: ReactNode;
}

export function PageHeroHeader({
  activePage,
  onNavigate,
  imageSrc,
  imageAlt,
  objectPositionClassName = 'object-right md:object-[72%_center]',
  scrimClassName = 'bg-[linear-gradient(96deg,rgba(10,13,16,0.86)_0%,rgba(14,18,22,0.58)_48%,rgba(14,18,22,0.18)_78%,rgba(10,13,16,0.22)_100%)]',
  fallbackClassName = 'bg-[radial-gradient(circle_at_76%_42%,#55646f_0%,#253038_46%,#12171b_100%)]',
  minHeightClassName = 'min-h-[400px] sm:min-h-[450px] lg:min-h-[500px]',
  eyebrow,
  title,
  description,
  ctaLabel,
  onCtaClick,
  rightSlot,
  children,
}: PageHeroHeaderProps) {
  const [imgFailed, setImgFailed] = useState(false);

  return (
    <section
      className={`relative w-full ${minHeightClassName} flex flex-col justify-between bg-[#14191d] overflow-hidden`}
    >
      {!imgFailed ? (
        <motion.img
          src={imageSrc}
          alt={imageAlt}
          referrerPolicy="no-referrer"
          onError={() => setImgFailed(true)}
          initial={{ scale: 1.03, opacity: 0.94 }}
          animate={{ scale: 1, opacity: 1 }}
          transition={{ duration: 0.85, ease: EASE_SMOOTH }}
          className={`absolute inset-0 w-full h-full object-cover ${objectPositionClassName} select-none`}
        />
      ) : (
        <div aria-hidden="true" className={`absolute inset-0 ${fallbackClassName}`} />
      )}

      {/* Mobile darkening veil + page-specific directional scrim */}
      <div aria-hidden="true" className="absolute inset-0 bg-[#0c0e11]/45 md:bg-transparent" />
      <div aria-hidden="true" className={`absolute inset-0 ${scrimClassName}`} />
      <div
        aria-hidden="true"
        className="absolute inset-x-0 bottom-0 h-[40%] bg-gradient-to-t from-[#0c0c0e]/75 via-[#0c0c0e]/24 to-transparent"
      />
      <div
        aria-hidden="true"
        className="absolute inset-x-0 top-0 h-[120px] bg-gradient-to-b from-[#0b0d10]/55 to-transparent"
      />

      {/* Overlay Top Navigation */}
      <SiteHeader activePage={activePage} onNavigate={onNavigate} variant="overlay" />

      {/* Header Content */}
      <div className="relative z-10 mx-auto w-full max-w-[1380px] flex-1 flex flex-col justify-end px-6 sm:px-10 lg:px-14 pt-12 sm:pt-16 pb-12 sm:pb-16">
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-8">
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45, ease: EASE_SMOOTH }}
            className="max-w-[650px]"
          >
            <p className="text-[13px] font-medium tracking-[0.02em] text-[#cdfa2e] mb-3">
              {eyebrow}
            </p>
            <h1
              className="font-display font-medium text-white tracking-[-0.03em] leading-[1.06] text-[clamp(2.1rem,4.1vw,3.5rem)]"
              style={{ textWrap: 'balance' }}
            >
              {title}
            </h1>
            <p className="mt-4 text-[15px] sm:text-[17px] leading-[1.6] text-white/88 max-w-[540px]">
              {description}
            </p>
            {ctaLabel && onCtaClick && (
              <div className="mt-7">
                <SplitLimeButton label={ctaLabel} onClick={onCtaClick} />
              </div>
            )}
            {children}
          </motion.div>

          {rightSlot && (
            <motion.div
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45, delay: 0.08, ease: EASE_SMOOTH }}
              className="shrink-0"
            >
              {rightSlot}
            </motion.div>
          )}
        </div>
      </div>
    </section>
  );
}
