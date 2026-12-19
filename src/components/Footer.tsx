import type { PageId } from './SiteHeader';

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
    <footer className="bg-white border-t border-[#e4e9ee] px-6 sm:px-10 lg:px-14 py-10">
      <div className="mx-auto max-w-[1300px] flex flex-col sm:flex-row sm:items-center justify-between gap-6">
        <button
          type="button"
          onClick={() => onNavigate('home')}
          className="flex items-center gap-2.5 cursor-pointer self-start sm:self-auto"
        >
          <svg
            width="20"
            height="20"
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
          <span className="font-display text-[15px] font-semibold text-[#101b22]">AASTRA</span>
          <span aria-hidden="true" className="text-[#a0adb6]">
            ·
          </span>
          <span className="text-[13px] text-[#60717d]">Voice-Controlled Business Workspace</span>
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

        <p className="text-[13px] text-[#6b7a85]">© 2026 AASTRA</p>
      </div>
    </footer>
  );
}
