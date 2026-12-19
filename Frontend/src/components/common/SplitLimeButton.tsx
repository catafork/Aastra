import { ArrowRight } from 'lucide-react';

interface SplitLimeButtonProps {
  label: string;
  onClick?: () => void;
  href?: string;
  size?: 'sm' | 'md';
  type?: 'button' | 'submit';
  ariaLabel?: string;
  disabled?: boolean;
  className?: string;
}

export function SplitLimeButton({
  label,
  onClick,
  href,
  size = 'md',
  type = 'button',
  ariaLabel,
  disabled = false,
  className = '',
}: SplitLimeButtonProps) {
  const padText = size === 'sm' ? 'px-4 py-2 text-[13px]' : 'px-5 py-3 text-sm';
  const padIcon = size === 'sm' ? 'w-9 h-9' : 'w-11 h-11';

  const inner = (
    <>
      <span
        className={`inline-flex items-center justify-center rounded-xl bg-[#cdfa2e] font-semibold tracking-[-0.01em] text-[#0e1710] whitespace-nowrap transition-colors duration-150 group-hover:bg-[#bef015] ${padText}`}
      >
        {label}
      </span>
      <span
        aria-hidden="true"
        className={`inline-flex items-center justify-center rounded-xl bg-[#cdfa2e] text-[#0e1710] shrink-0 transition-all duration-150 group-hover:bg-[#bef015] group-hover:translate-x-0.5 ${padIcon}`}
      >
        <ArrowRight className={size === 'sm' ? 'w-4 h-4 stroke-[2.2]' : 'w-[18px] h-[18px] stroke-[2.2]'} />
      </span>
    </>
  );

  const wrapperClass = `group inline-flex items-center gap-[3px] whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#cdfa2e] focus-visible:ring-offset-2 focus-visible:ring-offset-[#16181a] rounded-xl active:scale-[0.98] transition-transform duration-150 ${className}`;

  if (href) {
    return (
      <a href={href} aria-label={ariaLabel || label} className={wrapperClass} onClick={onClick}>
        {inner}
      </a>
    );
  }

  return (
    <button
      type={type}
      disabled={disabled}
      aria-label={ariaLabel || label}
      onClick={onClick}
      className={`${wrapperClass} ${disabled ? 'opacity-60 pointer-events-none' : ''}`}
    >
      {inner}
    </button>
  );
}
