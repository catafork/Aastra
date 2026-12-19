import { useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Menu, X } from 'lucide-react';
import { SplitLimeButton } from './SplitLimeButton';
import { EASE_SMOOTH } from './MotionPrimitives';
import { useAuth } from './AuthContext';

export type PageId = 'home' | 'capabilities' | 'workflow' | 'security' | 'login' | 'workspace';

interface SiteHeaderProps {
  activePage: PageId;
  onNavigate: (page: PageId) => void;
  variant?: 'overlay' | 'solid';
}

const NAV_ITEMS: { id: PageId; label: string }[] = [
  { id: 'home', label: 'Home' },
  { id: 'capabilities', label: 'Capabilities' },
  { id: 'workflow', label: 'Workflow' },
  { id: 'security', label: 'Privacy' },
];

export function SiteHeader({ activePage, onNavigate, variant = 'solid' }: SiteHeaderProps) {
  const { user } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const isOverlay = variant === 'overlay';

  const handleSelect = (page: PageId) => {
    setMobileMenuOpen(false);
    onNavigate(page);
  };

  const primaryPage: PageId = user ? 'workspace' : 'login';
  const primaryLabel = user ? 'Workspace' : 'Log In';

  return (
    <div
      className={
        isOverlay
          ? 'relative z-20 w-full'
          : 'sticky top-0 z-30 w-full bg-white/95 backdrop-blur-md border-b border-[#e4e9ee]'
      }
    >
      <header className="mx-auto max-w-[1380px] flex items-center justify-between gap-8 px-6 sm:px-10 lg:px-14 py-4">
        {/* Zone 1: Brand mark */}
        <a
          href="#/"
          onClick={(e) => {
            e.preventDefault();
            handleSelect('home');
          }}
          className={`inline-flex items-center gap-2.5 whitespace-nowrap shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#cdfa2e] rounded-md ${
            isOverlay ? 'text-white' : 'text-[#101b22]'
          }`}
        >
          <svg
            width="24"
            height="24"
            viewBox="0 0 28 28"
            fill="none"
            aria-hidden="true"
            className="shrink-0"
          >
            <circle cx="14" cy="14" r="12" fill="#cdfa2e" />
            <path
              d="M8.5 15.5V12.5M12 18.5V9.5M15.5 16.5V11.5M19 15V13"
              stroke="#0e1710"
              strokeWidth="2.3"
              strokeLinecap="round"
            />
          </svg>
          <span className="font-display text-[18px] font-semibold tracking-[-0.02em] leading-none">
            AASTRA
          </span>
        </a>

        {/* Zone 2: Clean single-line links */}
        <nav
          aria-label="Primary navigation"
          className={`hidden md:flex items-center gap-7 lg:gap-9 text-[14px] font-medium ${
            isOverlay ? 'text-white/90' : 'text-[#4d5f6b]'
          }`}
        >
          {NAV_ITEMS.map((item) => {
            const isActive = activePage === item.id;
            return (
              <a
                key={item.id}
                href={item.id === 'home' ? '#/' : `#/${item.id}`}
                aria-current={isActive ? 'page' : undefined}
                onClick={(e) => {
                  e.preventDefault();
                  handleSelect(item.id);
                }}
                className={`relative whitespace-nowrap shrink-0 py-1.5 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#cdfa2e] rounded-sm ${
                  isOverlay
                    ? isActive
                      ? 'text-white'
                      : 'hover:text-white'
                    : isActive
                      ? 'text-[#101b22]'
                      : 'hover:text-[#101b22]'
                }`}
              >
                {item.label}
                {isActive && (
                  <motion.span
                    layoutId={isOverlay ? 'nav-underline-overlay' : 'nav-underline-solid'}
                    transition={{ duration: 0.25, ease: EASE_SMOOTH }}
                    className={`absolute inset-x-0 -bottom-0.5 h-[2px] ${
                      isOverlay ? 'bg-[#cdfa2e]' : 'bg-[#101b22]'
                    }`}
                  />
                )}
              </a>
            );
          })}
        </nav>

        {/* Zone 3: Sign In / Workspace button + mobile menu */}
        <div className="flex items-center gap-3 shrink-0">
          <div className="hidden md:block">
            <SplitLimeButton
              label={primaryLabel}
              size="sm"
              onClick={() => handleSelect(primaryPage)}
              ariaLabel={user ? 'Open your business workspace' : 'Log in to your business account'}
              className={isOverlay ? '' : 'focus-visible:ring-offset-white'}
            />
          </div>
          <button
            type="button"
            aria-label={mobileMenuOpen ? 'Close navigation menu' : 'Open navigation menu'}
            aria-expanded={mobileMenuOpen}
            onClick={() => setMobileMenuOpen((prev) => !prev)}
            className={`md:hidden inline-flex items-center justify-center w-10 h-10 rounded-lg border transition-colors cursor-pointer ${
              isOverlay
                ? 'bg-[#13232e]/60 text-white border-white/25 backdrop-blur-sm hover:bg-[#13232e]/80'
                : 'bg-[#f4f7f9] text-[#101b22] border-[#dfe6ec] hover:bg-[#e8eff3]'
            }`}
          >
            {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
          </button>
        </div>
      </header>

      {/* Mobile Drawer */}
      <AnimatePresence>
        {mobileMenuOpen && (
          <motion.nav
            key="mobile-nav"
            aria-label="Mobile navigation"
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.2, ease: EASE_SMOOTH }}
            className={`md:hidden mx-5 mb-3 p-4 rounded-xl border flex flex-col gap-1 ${
              isOverlay
                ? 'bg-[#13222b]/95 text-white border-white/15 backdrop-blur-md'
                : 'bg-white text-[#101b22] border-[#dfe6ec] shadow-lg'
            }`}
          >
            {NAV_ITEMS.map((item) => {
              const isActive = activePage === item.id;
              return (
                <a
                  key={item.id}
                  href={item.id === 'home' ? '#/' : `#/${item.id}`}
                  aria-current={isActive ? 'page' : undefined}
                  onClick={(e) => {
                    e.preventDefault();
                    handleSelect(item.id);
                  }}
                  className={`px-3 py-2.5 rounded-lg text-[15px] font-medium transition-colors ${
                    isOverlay
                      ? isActive
                        ? 'bg-white/15 text-[#cdfa2e]'
                        : 'text-white/95 hover:bg-white/10'
                      : isActive
                        ? 'bg-[#f4f7f9] text-[#101b22] font-semibold'
                        : 'text-[#4d5f6b] hover:bg-[#f4f7f9] hover:text-[#101b22]'
                  }`}
                >
                  {item.label}
                </a>
              );
            })}
            <div
              className={`pt-2 mt-1 border-t ${isOverlay ? 'border-white/10' : 'border-[#e5ecf1]'}`}
            >
              <SplitLimeButton
                label={primaryLabel}
                size="sm"
                onClick={() => handleSelect(primaryPage)}
                className={isOverlay ? '' : 'focus-visible:ring-offset-white'}
              />
            </div>
          </motion.nav>
        )}
      </AnimatePresence>
    </div>
  );
}
