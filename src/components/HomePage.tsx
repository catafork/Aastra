import { HeroSection } from './HeroSection';
import { RevealBlock } from './MotionPrimitives';
import type { PageId } from './SiteHeader';
import { SplitLimeButton } from './SplitLimeButton';

interface HomePageProps {
  onNavigate: (page: PageId) => void;
}

const HIGHLIGHTS = [
  {
    step: '01',
    title: 'Log every transaction',
    body: 'Keep sales, sales returns, purchases, purchase returns, expenses, and other income organized inside one ledger.',
  },
  {
    step: '02',
    title: 'See returns & profit clearly',
    body: 'Totals update automatically as you add or edit entries so business owners always know where cash stands.',
  },
  {
    step: '03',
    title: 'Use your voice or add manually',
    body: 'Turn on AASTRA to speak entries hands-free, or use the quick entry button to type them directly.',
  },
];

export function HomePage({ onNavigate }: HomePageProps) {
  return (
    <>
      <HeroSection onNavigate={onNavigate} />

      <section className="py-20 sm:py-24 px-6 sm:px-10 lg:px-14 bg-white">
        <div className="mx-auto max-w-[1300px]">
          <RevealBlock className="flex flex-col md:flex-row md:items-end justify-between gap-6 mb-14">
            <div className="max-w-xl">
              <p className="text-[12px] font-medium uppercase tracking-[0.08em] text-[#60717d]">
                Simple by design
              </p>
              <h2
                className="mt-2 font-display font-semibold text-[#101b22] tracking-[-0.025em] leading-[1.12] text-[clamp(1.75rem,2.8vw,2.4rem)]"
                style={{ textWrap: 'balance' }}
              >
                One assistant to help business owners manage their ledger
              </h2>
            </div>
            <SplitLimeButton
              label="Log In"
              onClick={() => onNavigate('login')}
              className="focus-visible:ring-offset-white shrink-0"
            />
          </RevealBlock>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-10">
            {HIGHLIGHTS.map((item, idx) => (
              <RevealBlock key={item.step} delay={idx * 0.06}>
                <div className="pt-6 border-t border-[#101b22]/15">
                  <p className="font-mono text-[12px] text-[#60717d]">{item.step}</p>
                  <h3 className="mt-3 font-display text-[19px] font-semibold text-[#101b22] tracking-[-0.015em] leading-[1.3]">
                    {item.title}
                  </h3>
                  <p className="mt-2.5 text-[15px] leading-[1.6] text-[#4d5f6b]">{item.body}</p>
                </div>
              </RevealBlock>
            ))}
          </div>
        </div>
      </section>
    </>
  );
}
