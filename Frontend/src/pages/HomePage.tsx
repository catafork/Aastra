import { HeroSection } from '../components/sections/HeroSection';
import { RevealBlock } from '../components/common/MotionPrimitives';
import { SplitLimeButton } from '../components/common/SplitLimeButton';
import type { PageId } from '../types';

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
    title: 'Voice or manual entry',
    body: 'Switch voice on to dictate transactions hands-free, or log them directly from the quick entry form.',
  },
];

export function HomePage({ onNavigate }: HomePageProps) {
  return (
    <>
      <HeroSection onNavigate={onNavigate} />

      {/* Three Core Principles */}
      <section className="py-20 sm:py-24 px-6 sm:px-10 lg:px-14 bg-white">
        <div className="mx-auto max-w-[1300px]">
          <RevealBlock className="flex flex-col md:flex-row md:items-end justify-between gap-6 mb-14">
            <div className="max-w-xl">
              <p className="text-[13px] font-medium text-[#60717d]">
                Built for daily bookkeeping
              </p>
              <h2
                className="mt-2 font-display font-semibold text-[#101b22] tracking-[-0.025em] leading-[1.12] text-[clamp(1.75rem,2.8vw,2.4rem)]"
                style={{ textWrap: 'balance' }}
              >
                Run the counter. Keep every entry straight.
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
                  <p className="font-mono tabular-nums text-[12px] text-[#60717d]">{item.step}</p>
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

      {/* Editorial Photo Band 1 — Shop Owner */}
      <section className="py-16 sm:py-22 px-6 sm:px-10 lg:px-14 bg-[#f4f7f9] border-t border-[#e5ecf1]">
        <div className="mx-auto max-w-[1300px] grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-14 items-center">
          <RevealBlock className="lg:col-span-5 order-2 lg:order-1">
            <p className="text-[13px] font-medium text-[#60717d]">At the counter</p>
            <h2
              className="mt-2 font-display font-semibold text-[#101b22] tracking-[-0.025em] leading-[1.14] text-[clamp(1.7rem,2.6vw,2.25rem)]"
              style={{ textWrap: 'balance' }}
            >
              Built for real shops, not accounting departments
            </h2>
            <p className="mt-4 text-[15.5px] leading-[1.65] text-[#4d5f6b]">
              Say who bought what while your hands stay busy with customers. Every spoken line
              appears live on screen and waits for a quick confirmation before touching your books.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-6 text-[13.5px] font-medium text-[#101b22]">
              <button
                type="button"
                onClick={() => onNavigate('capabilities')}
                className="underline underline-offset-4 decoration-[#101b22]/30 hover:decoration-[#101b22] transition-colors cursor-pointer"
              >
                Explore capabilities
              </button>
              <button
                type="button"
                onClick={() => onNavigate('workflow')}
                className="text-[#4d5f6b] hover:text-[#101b22] transition-colors cursor-pointer"
              >
                See how it works →
              </button>
            </div>
          </RevealBlock>

          <RevealBlock delay={0.08} className="lg:col-span-7 order-1 lg:order-2">
            <div className="squircle-xl overflow-hidden border border-[#dfe6ec] bg-[#e9eef2] aspect-[4/3]">
              <img
                src="/assets/aistudio/shop_owner_counter_1797701775613_3e453d74.jpg"
                alt="Neighborhood shop owner reviewing daily sales on a laptop behind a wooden-shelved counter"
                referrerPolicy="no-referrer"
                className="w-full h-full object-cover object-center"
              />
            </div>
          </RevealBlock>
        </div>
      </section>

      {/* Editorial Photo Band 2 — Paperwork & Clear Totals */}
      <section className="py-16 sm:py-22 px-6 sm:px-10 lg:px-14 bg-white border-t border-[#e5ecf1]">
        <div className="mx-auto max-w-[1300px] grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-14 items-center">
          <RevealBlock className="lg:col-span-7">
            <div className="squircle-xl overflow-hidden border border-[#dfe6ec] bg-[#e9eef2] aspect-[4/3]">
              <img
                src="/assets/aistudio/aastra_invoice_desk_1797681711379_08ef2c30.jpg"
                alt="Printed business invoice next to a laptop and espresso cup on a stone desk"
                referrerPolicy="no-referrer"
                className="w-full h-full object-cover object-center"
              />
            </div>
          </RevealBlock>

          <RevealBlock delay={0.08} className="lg:col-span-5">
            <p className="text-[13px] font-medium text-[#60717d]">Clean records</p>
            <h2
              className="mt-2 font-display font-semibold text-[#101b22] tracking-[-0.025em] leading-[1.14] text-[clamp(1.7rem,2.6vw,2.25rem)]"
              style={{ textWrap: 'balance' }}
            >
              Every return, supplier bill, and favorite buyer in one place
            </h2>
            <p className="mt-4 text-[15.5px] leading-[1.65] text-[#4d5f6b]">
              Keep customer refunds separate from sales, track supplier purchases accurately, and
              star the repeat buyers and retailers you work with every week.
            </p>
            <div className="mt-7">
              <SplitLimeButton
                label="Get Started"
                onClick={() => onNavigate('login')}
                className="focus-visible:ring-offset-white"
              />
            </div>
          </RevealBlock>
        </div>
      </section>
    </>
  );
}
