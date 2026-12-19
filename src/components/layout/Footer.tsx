import { AastraLogo } from '../common/AastraLogo';
import { ThemeToggle } from '../common/ThemeToggle';
import type { PageId } from '../../types';

interface FooterProps {
  onNavigate: (page: PageId) => void;
}

const FOOTER_LINKS: { id: PageId; label: string }[] = [
  { id: 'home', label: 'Home' },
  { id: 'capabilities', label: 'Capabilities' },
  { id: 'workflow', label: 'Workflow' },
  { id: 'security', label: 'Privacy' },
  { id: 'login', label: 'Log In' },
];

export function Footer({ onNavigate }: FooterProps) {
  return (
    <footer className="bg-white border-t border-[#e4e9ee] px-6 sm:px-10 lg:px-14 py-9 transition-colors duration-200">
      <div className="mx-auto max-w-[1300px] flex flex-col lg:flex-row lg:items-center justify-between gap-6">
        <button
          type="button"
          onClick={() => onNavigate('home')}
          aria-label="Home"
          className="flex items-center gap-3 cursor-pointer self-start lg:self-auto"
        >
          <AastraLogo surface="auto" height={28} alt="AASTRA" />
          <span className="text-[13px] text-[#60717d]">Voice Ledger Workspace</span>
        </button>

        <nav
          aria-label="Footer navigation"
          className="flex flex-wrap items-center gap-6 text-[13px] text-[#4d5f6b]"
        >
          {FOOTER_LINKS.map((item) => (
            <a
              key={item.id}
              href={item.id === 'home' ? '#/' : `#/${item.id}`}
              onClick={(e) => {
                e.preventDefault();
                onNavigate(item.id);
              }}
              className="hover:text-[#101b22] transition-colors"
            >
              {item.label}
            </a>
          ))}
        </nav>

        <div className="flex flex-wrap items-center gap-4">
          <ThemeToggle />
          <p className="text-[13px] text-[#6b7a85]">© 2026</p>
        </div>
      </div>
    </footer>
  );
}
