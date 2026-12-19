import { motion } from 'framer-motion';
import { Database, Eye, Lock, MicOff, ShieldCheck, UserCheck } from 'lucide-react';
import { EASE_SMOOTH } from './MotionPrimitives';

const PRIVACY_PILLARS = [
  {
    icon: Lock,
    title: 'Salted & hashed passwords',
    description:
      'Every business account signs in with its own username and password. Passwords are never stored as plain text — they are salted and hashed securely on the server.',
  },
  {
    icon: Database,
    title: 'Isolated business records',
    description:
      'Every ledger entry, stock item, and favorite customer or retailer belongs strictly to the signed-in account and cannot be viewed by another business.',
  },
  {
    icon: ShieldCheck,
    title: 'Permission before saving',
    description:
      'AASTRA never edits your ledger silently. Spoken or typed commands pause on a clear review card until you tap Approve & Save.',
  },
  {
    icon: Eye,
    title: 'Live transcript transparency',
    description:
      'Whatever AASTRA hears is typed immediately in front of you so you can confirm names, quantities, and totals before anything is recorded.',
  },
  {
    icon: MicOff,
    title: 'Voice toggle always in your control',
    description:
      'Microphone listening only runs when you turn Enable AASTRA on. Tap it again anytime to switch voice off instantly.',
  },
  {
    icon: UserCheck,
    title: 'No forced email or social login',
    description:
      'Simple username and password access keeps onboarding fast for shop owners — recovery email is completely optional.',
  },
];

export function SecurityAndRequestSection() {
  return (
    <section
      id="security"
      className="min-h-[calc(100vh-76px)] py-16 sm:py-22 px-6 sm:px-10 lg:px-14 bg-[#0f1920] text-white"
    >
      <div className="mx-auto max-w-[1260px]">
        <motion.div
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, ease: EASE_SMOOTH }}
          className="max-w-2xl mb-12"
        >
          <p className="text-[12px] font-medium uppercase tracking-[0.08em] text-[#cdfa2e] mb-3">
            Privacy
          </p>
          <h1
            className="font-display font-semibold text-white tracking-[-0.03em] leading-[1.08] text-[clamp(2.1rem,3.8vw,3.3rem)]"
            style={{ textWrap: 'balance' }}
          >
            Your business ledger stays private and in your control
          </h1>
          <p className="mt-4 text-[16px] leading-[1.6] text-[#bfcdd6]">
            Every control in AASTRA is designed around clarity, explicit permission, and private
            separation between business accounts.
          </p>
        </motion.div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {PRIVACY_PILLARS.map(({ icon: Icon, title, description }, idx) => (
            <motion.article
              key={title}
              initial={{ opacity: 0, y: 16 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.15 }}
              transition={{ duration: 0.4, delay: idx * 0.05, ease: EASE_SMOOTH }}
              whileHover={{ y: -4 }}
              className="squircle-lg bg-white/[0.06] border border-white/12 p-7 flex flex-col gap-5 hover:bg-white/[0.09] transition-colors"
            >
              <div className="w-11 h-11 squircle-sm bg-white/10 border border-white/14 flex items-center justify-center text-[#cdfa2e]">
                <Icon className="w-5 h-5 stroke-[1.9]" />
              </div>
              <div>
                <h2 className="font-display text-[18px] font-semibold text-white tracking-[-0.015em]">
                  {title}
                </h2>
                <p className="mt-2 text-[14px] leading-[1.6] text-[#bfcdd6]">{description}</p>
              </div>
            </motion.article>
          ))}
        </div>
      </div>
    </section>
  );
}
