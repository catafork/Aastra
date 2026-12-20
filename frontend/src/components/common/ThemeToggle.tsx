import { motion } from 'framer-motion';
import { Moon, Sun } from 'lucide-react';
import { useTheme } from '../../context/ThemeContext';
import { EASE_SMOOTH } from './MotionPrimitives';

interface ThemeToggleProps {
  className?: string;
}

export function ThemeToggle({ className = '' }: ThemeToggleProps) {
  const { resolvedTheme, setThemePreference } = useTheme();
  const isDark = resolvedTheme === 'dark';

  return (
    <div
      role="group"
      aria-label="Color theme"
      className={`inline-flex items-center p-1 squircle-btn bg-[#f0f2f4] dark:bg-[#141417] border border-[#dce4eb] dark:border-[#2a2a30] ${className}`}
    >
      <button
        type="button"
        onClick={() => setThemePreference('light')}
        aria-pressed={!isDark}
        aria-label="Switch to light theme"
        className={`relative inline-flex items-center gap-1.5 px-3 py-1.5 squircle-sm text-[12px] font-medium transition-colors cursor-pointer whitespace-nowrap ${
          !isDark ? 'text-[#101b22]' : 'text-[#82828b] hover:text-[#f4f4f5]'
        }`}
      >
        {!isDark && (
          <motion.span
            layoutId="theme-toggle-thumb"
            transition={{ duration: 0.2, ease: EASE_SMOOTH }}
            className="absolute inset-0 squircle-sm bg-white shadow-[0_1px_4px_rgba(16,27,34,0.1)]"
          />
        )}
        <Sun className="w-3.5 h-3.5 relative z-10" />
        <span className="relative z-10">Light</span>
      </button>

      <button
        type="button"
        onClick={() => setThemePreference('dark')}
        aria-pressed={isDark}
        aria-label="Switch to dark theme"
        className={`relative inline-flex items-center gap-1.5 px-3 py-1.5 squircle-sm text-[12px] font-medium transition-colors cursor-pointer whitespace-nowrap ${
          isDark ? 'text-[#f4f4f5]' : 'text-[#5c6f7c] hover:text-[#101b22]'
        }`}
      >
        {isDark && (
          <motion.span
            layoutId="theme-toggle-thumb"
            transition={{ duration: 0.2, ease: EASE_SMOOTH }}
            className="absolute inset-0 squircle-sm bg-[#27272c] border border-white/10"
          />
        )}
        <Moon className="w-3.5 h-3.5 relative z-10" />
        <span className="relative z-10">Dark</span>
      </button>
    </div>
  );
}
