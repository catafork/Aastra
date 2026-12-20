import { useState } from 'react';
import { motion } from 'framer-motion';
import { Check, Copy, Mic, Play, Terminal } from 'lucide-react';
import { COMMAND_GUIDE, type CommandGuideItem } from '../../utils/aastraEngine';
import { EASE_SMOOTH } from '../common/MotionPrimitives';

interface CommandsTabProps {
  onTryCommand: (phrase: string) => void;
}

const GROUPS = [
  'All',
  'Sales',
  'Returns',
  'Purchases',
  'Expenses & Income',
  'Favorites',
  'Stock',
] as const;

export function CommandsTab({ onTryCommand }: CommandsTabProps) {
  const [group, setGroup] = useState<(typeof GROUPS)[number]>('All');
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const visible: CommandGuideItem[] =
    group === 'All' ? COMMAND_GUIDE : COMMAND_GUIDE.filter((c) => c.group === group);

  const handleCopy = (item: CommandGuideItem) => {
    void navigator.clipboard?.writeText(item.phrase).catch(() => undefined);
    setCopiedId(item.id);
    window.setTimeout(() => setCopiedId((prev) => (prev === item.id ? null : prev)), 1500);
  };

  return (
    <section className="bg-white border border-[#dde4ea] squircle-lg p-5 sm:p-6 space-y-5 flex-1 shadow-[0_8px_28px_-22px_rgba(16,27,34,0.16)]">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-[19px] font-semibold text-[#101b22] flex items-center gap-2">
            <Terminal className="w-5 h-5 text-[#5c7e98]" />
            Voice Commands Guide
          </h2>
          <p className="text-[12.5px] text-[#60717d] mt-0.5">
            Start any spoken command with <strong>&ldquo;Aastra&rdquo;</strong> — click{' '}
            <strong>Try</strong> to see it typed live and parsed inside the voice panel.
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 px-3 py-1.5 squircle-btn bg-[#eef6d4] text-[#415308] text-[12px] font-semibold self-start sm:self-auto">
          <Mic className="w-3.5 h-3.5" />
          Voice activated
        </span>
      </div>

      {/* Category Filter Pills */}
      <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
        {GROUPS.map((g) => {
          const active = group === g;
          return (
            <button
              key={g}
              type="button"
              onClick={() => setGroup(g)}
              className={`px-3 py-1.5 squircle-btn text-[12px] font-medium whitespace-nowrap transition-colors cursor-pointer ${
                active
                  ? 'bg-[#101b22] text-white'
                  : 'bg-[#f2f5f7] text-[#526370] hover:text-[#101b22]'
              }`}
            >
              {g}
            </button>
          );
        })}
      </div>

      {/* Command Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {visible.map((item) => {
          const isCopied = copiedId === item.id;
          return (
            <motion.article
              key={item.id}
              layout
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.2, ease: EASE_SMOOTH }}
              className="p-4 squircle-md bg-[#f7f9fb] border border-[#e5ecf1] flex flex-col justify-between gap-3 hover:border-[#c3d0da] transition-colors"
            >
              <div>
                <div className="flex items-center justify-between gap-2 mb-2">
                  <span className="px-2.5 py-0.5 squircle-btn bg-white border border-[#dfe6ec] text-[11px] font-medium text-[#526370]">
                    {item.group}
                  </span>
                  <span className="text-[11px] font-semibold text-[#1c5e3a]">
                    → {item.resultCategory}
                  </span>
                </div>
                <p className="font-display text-[15px] font-semibold text-[#101b22] leading-[1.35]">
                  &ldquo;{item.phrase}&rdquo;
                </p>
                <p className="mt-1.5 text-[12.5px] leading-[1.5] text-[#526370]">
                  {item.description}
                </p>
              </div>

              <div className="flex items-center gap-2 pt-2 border-t border-[#e8eef3]">
                <button
                  type="button"
                  onClick={() => onTryCommand(item.phrase)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 squircle-sm bg-[#101b22] text-white text-[12px] font-medium hover:bg-[#1e2e3a] transition-colors cursor-pointer"
                >
                  <Play className="w-3 h-3 fill-current" />
                  Try
                </button>
                <button
                  type="button"
                  onClick={() => handleCopy(item)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 squircle-sm bg-white border border-[#dfe6ec] text-[#526370] text-[12px] font-medium hover:text-[#101b22] transition-colors cursor-pointer"
                >
                  {isCopied ? (
                    <>
                      <Check className="w-3 h-3 text-[#1c5e3a]" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="w-3 h-3" />
                      Copy
                    </>
                  )}
                </button>
              </div>
            </motion.article>
          );
        })}
      </div>
    </section>
  );
}
