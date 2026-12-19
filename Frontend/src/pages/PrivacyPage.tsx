import { useState } from 'react';
import { motion } from 'framer-motion';
import { ArrowRight } from 'lucide-react';
import { EASE_SMOOTH, RevealBlock } from '../components/common/MotionPrimitives';
import { PageHeroHeader } from '../components/layout/PageHeroHeader';
import type { PageId } from '../types';

interface PrivacyPageProps {
  onNavigate: (page: PageId) => void;
}

const PRIVACY_HEADER_IMAGE =
  '/src/assets/images/privacy_header_bleed_1797703635381.jpg';

const PRIVACY_PRINCIPLES = [
  {
    index: '01',
    title: 'Salted & hashed passwords',
    description:
      'Every business account signs in with its own username and password. Passwords are salted and hashed with SHA-256 — never stored as plain text.',
  },
  {
    index: '02',
    title: 'Isolated business records',
    description:
      'Ledger entries, inventory items, and favorite contacts belong strictly to the signed-in account and stay separate from every other shop.',
  },
  {
    index: '03',
    title: 'Explicit approval before saving',
    description:
      'Nothing enters your ledger silently. Both spoken and typed commands pause on a summary card until you confirm and save.',
  },
  {
    index: '04',
    title: 'Live transcript visibility',
    description:
      'Every word picked up by the microphone appears on screen immediately so you verify names, quantities, and rupee amounts in real time.',
  },
  {
    index: '05',
    title: 'Manual microphone control',
    description:
      'Listening only runs when you switch voice on inside your workspace. Tap the button again anytime to stop listening right away.',
  },
  {
    index: '06',
    title: 'Optional recovery email',
    description:
      'Create your account with just a username and password — recovery email is completely optional and no social login is required.',
  },
];

const PERMISSION_SPECS = [
  {
    label: 'Microphone listening',
    defaultBehavior: 'Off by default',
    description:
      'Voice transcription only runs while you actively enable voice inside the workspace and stops immediately when switched off.',
  },
  {
    label: 'Approval before saving',
    defaultBehavior: 'On before every save',
    description:
      'Every detected sale, return, purchase, or expense pauses on a summary card until you explicitly confirm it.',
  },
  {
    label: 'Separate account workspace',
    defaultBehavior: 'Always enforced',
    description:
      'Inventory, ledger history, and starred parties stay scoped strictly to the signed-in business profile.',
  },
] as const;

export function PrivacyPage({ onNavigate }: PrivacyPageProps) {
  const [officeImgFailed, setOfficeImgFailed] = useState(false);

  return (
    <section id="security" className="min-h-screen bg-[#f4f7f9] transition-colors duration-200">
      {/* Unique Fluted-Glass Sanctuary Full-Bleed Header */}
      <PageHeroHeader
        activePage="security"
        onNavigate={onNavigate}
        imageSrc={PRIVACY_HEADER_IMAGE}
        imageAlt="Quiet private study behind tall fluted frosted glass partitions with dark anodized mullions and an olive branch silhouette"
        objectPositionClassName="object-[72%_center]"
        scrimClassName="bg-[linear-gradient(96deg,rgba(10,13,13,0.9)_0%,rgba(14,18,18,0.62)_45%,rgba(14,18,18,0.14)_74%,rgba(10,13,13,0.18)_100%)]"
        fallbackClassName="bg-[radial-gradient(circle_at_76%_42%,#636d6a_0%,#252c2b_50%,#111414_100%)]"
        eyebrow="Privacy"
        title="Your ledger stays private and under your control"
        description="Built around quiet restraint: separate shop accounts, explicit approval before saving, and clear manual control over listening."
        ctaLabel="Create private account"
        onCtaClick={() => onNavigate('login')}
      />

      {/* Band 1: Broadsheet Manifesto (Sticky Left Heading + Ruled Right List) */}
      <div className="px-6 sm:px-10 lg:px-14 py-16 sm:py-22 bg-white border-b border-[#e4e9ee]">
        <div className="mx-auto max-w-[1260px] grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-14">
          <div className="lg:col-span-5">
            <div className="lg:sticky lg:top-24">
              <p className="text-[13px] font-medium text-[#60717d]">Six quiet commitments</p>
              <h2
                className="mt-2 font-display text-[28px] sm:text-[36px] font-semibold text-[#101b22] tracking-[-0.025em] leading-[1.1]"
                style={{ textWrap: 'balance' }}
              >
                Privacy designed without clutter or hidden settings
              </h2>
              <p className="mt-4 text-[15.5px] leading-[1.68] text-[#4d5f6b] max-w-[400px]">
                Small business books belong to the owner behind the counter. Every choice below is
                built into the workspace from day one.
              </p>
            </div>
          </div>

          <div className="lg:col-span-7 divide-y divide-[#dfe6ec] border-y border-[#dfe6ec]">
            {PRIVACY_PRINCIPLES.map((item, idx) => (
              <motion.article
                key={item.index}
                initial={{ opacity: 0, y: 10 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.2 }}
                transition={{ duration: 0.34, delay: idx * 0.03, ease: EASE_SMOOTH }}
                className="py-7 grid grid-cols-12 gap-4 items-baseline"
              >
                <span className="col-span-2 sm:col-span-1 font-mono tabular-nums text-[12.5px] text-[#60717d]">
                  {item.index}
                </span>
                <div className="col-span-10 sm:col-span-11">
                  <h3 className="font-display text-[20px] font-semibold text-[#101b22] tracking-[-0.018em]">
                    {item.title}
                  </h3>
                  <p className="mt-2 text-[14.5px] leading-[1.65] text-[#4d5f6b] max-w-[560px]">
                    {item.description}
                  </p>
                </div>
              </motion.article>
            ))}
          </div>
        </div>
      </div>

      {/* Band 2: Frosted Study Photo + View-Only Safeguard Specifications */}
      <div className="px-6 sm:px-10 lg:px-14 py-16 sm:py-22 bg-[#f4f7f9]">
        <div className="mx-auto max-w-[1260px] grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 items-stretch">
          <RevealBlock className="lg:col-span-6 flex flex-col gap-3">
            <div className="flex-1 min-h-[290px] lg:min-h-[420px] squircle-xl overflow-hidden border border-[#dfe6ec] bg-[#e9eef2]">
              {!officeImgFailed ? (
                <img
                  src="/assets/aistudio/minimal_office_privacy_1797701776926_19608f15.jpg"
                  alt="Quiet minimalist business desk behind a frosted glass partition in morning daylight"
                  referrerPolicy="no-referrer"
                  onError={() => setOfficeImgFailed(true)}
                  className="w-full h-full object-cover object-center"
                />
              ) : (
                <div className="w-full h-full flex items-center justify-center p-8 text-[#4d5f6b] text-[14px]">
                  Quiet office desk behind frosted glass
                </div>
              )}
            </div>
            <p className="text-[12.5px] text-[#60717d]">
              Listening stays off by default and stops immediately whenever you turn it off.
            </p>
          </RevealBlock>

          <RevealBlock delay={0.05} className="lg:col-span-6 flex flex-col justify-center">
            <p className="text-[13px] font-medium text-[#60717d]">Permission model</p>
            <h2
              className="mt-2 font-display text-[26px] sm:text-[32px] font-semibold text-[#101b22] tracking-[-0.025em] leading-[1.14]"
              style={{ textWrap: 'balance' }}
            >
              How each safeguard works by default
            </h2>

            <dl className="mt-7 divide-y divide-[#d9e2ea] border-y border-[#d9e2ea]">
              {PERMISSION_SPECS.map((spec) => (
                <div key={spec.label} className="py-5">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <dt className="font-display text-[17px] font-semibold text-[#101b22] tracking-[-0.015em]">
                      {spec.label}
                    </dt>
                    <dd className="text-[13px] font-medium text-[#1c5e3a]">
                      {spec.defaultBehavior}
                    </dd>
                  </div>
                  <p className="mt-2 text-[14px] leading-[1.6] text-[#4d5f6b]">
                    {spec.description}
                  </p>
                </div>
              ))}
            </dl>
          </RevealBlock>
        </div>
      </div>

      {/* Band 3: Quiet Closing Strip */}
      <div className="px-6 sm:px-10 lg:px-14 pb-20 bg-[#f4f7f9]">
        <div className="mx-auto max-w-[1260px] pt-10 border-t border-[#d9e2ea] flex flex-col sm:flex-row sm:items-center justify-between gap-6">
          <div>
            <h2 className="font-display text-[22px] sm:text-[26px] font-semibold text-[#101b22] tracking-[-0.02em]">
              Ready for a calm, private ledger?
            </h2>
            <p className="mt-1 text-[14.5px] text-[#4d5f6b]">
              Sign in with just a username and password — no social login required.
            </p>
          </div>
          <button
            type="button"
            onClick={() => onNavigate('login')}
            className="self-start sm:self-center inline-flex items-center gap-2 px-5 py-3 squircle-btn bg-[#cdfa2e] text-[#0e1710] text-[14px] font-semibold hover:bg-[#bef015] transition-colors whitespace-nowrap shrink-0 cursor-pointer"
          >
            Open your account
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>
    </section>
  );
}
