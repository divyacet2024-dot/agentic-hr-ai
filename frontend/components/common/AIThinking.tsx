'use client';

import { motion } from 'framer-motion';
import { Sparkles } from 'lucide-react';

interface AIThinkingProps {
  message?: string;
  size?: 'sm' | 'md' | 'lg';
}

const sizeVariants = {
  sm: { dot: 'w-1.5 h-1.5', gap: 'gap-1', text: 'text-xs', icon: 'h-3 w-3' },
  md: { dot: 'w-2 h-2', gap: 'gap-1.5', text: 'text-sm', icon: 'h-4 w-4' },
  lg: { dot: 'w-2.5 h-2.5', gap: 'gap-2', text: 'text-base', icon: 'h-5 w-5' },
};

export default function AIThinking({ message = 'AI is thinking...', size = 'md' }: AIThinkingProps) {
  const variant = sizeVariants[size];
  
  const dotVariants = {
    animate: {
      y: ['0%', '-100%'],
      opacity: [0.3, 1],
    },
  };

  return (
    <div className="flex items-center gap-3">
      <div className={`flex items-center ${variant.gap}`}>
        {[0, 1, 2].map((i) => (
          <motion.div
            key={i}
            className={`rounded-full bg-gradient-to-br from-indigo-400 to-purple-500 ${variant.dot}`}
            variants={dotVariants}
            animate="animate"
            transition={{
              duration: 0.6,
              repeat: Infinity,
              repeatType: 'reverse',
              delay: i * 0.15,
              ease: 'easeInOut',
            }}
          />
        ))}
      </div>
      <span className={`text-slate-400 ${variant.text}`}>{message}</span>
    </div>
  );
}

export function AIThinkingInline({ message = 'Analyzing...' }: { message?: string }) {
  return (
    <div className="inline-flex items-center gap-2 rounded-full border border-indigo-500/20 bg-indigo-500/5 px-3 py-1.5">
      <motion.div
        className="h-2 w-2 rounded-full bg-indigo-400"
        animate={{
          scale: [1, 1.5, 1],
          opacity: [0.5, 1, 0.5],
        }}
        transition={{
          duration: 1.5,
          repeat: Infinity,
          ease: 'easeInOut',
        }}
      />
      <span className="text-xs text-indigo-200">{message}</span>
    </div>
  );
}