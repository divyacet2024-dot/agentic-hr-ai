'use client';

import { motion } from 'framer-motion';
import { LucideIcon } from 'lucide-react';
import { cn } from '@/lib/utils';

interface HolographicCardProps {
  icon: LucideIcon;
  title: string;
  description: string;
  delay: number;
  index: number;
  isVisible: boolean;
}

export default function HolographicCard({ 
  icon: Icon, 
  title, 
  description, 
  delay, 
  index,
  isVisible 
}: HolographicCardProps) {
  // Calculate position in a circular arrangement
  const angle = (index / 7) * 360 - 90; // Start from top, 7 cards
  const radius = 280;
  const x = Math.cos((angle * Math.PI) / 180) * radius;
  const y = Math.sin((angle * Math.PI) / 180) * radius;

  return (
    <motion.div
      initial={{ 
        opacity: 0, 
        scale: 0.5,
        x: 0,
        y: 0,
        rotateY: 0
      }}
      animate={{ 
        opacity: isVisible ? 1 : 0, 
        scale: isVisible ? 1 : 0.5,
        x: isVisible ? x : 0,
        y: isVisible ? y : 0,
        rotateY: isVisible ? 0 : 180,
      }}
      transition={{ 
        duration: 1.2, 
        delay: delay,
        ease: [0.23, 1, 0.32, 1]
      }}
      className={cn(
        'absolute flex h-36 w-44 flex-col items-center justify-center gap-3 rounded-3xl border p-4 text-center backdrop-blur-xl',
        'transition-all duration-500 hover:scale-110 hover:border-indigo-400/40 hover:shadow-lg hover:shadow-indigo-500/20',
        'border-white/10 bg-slate-900/40'
      )}
      style={{
        transformStyle: 'preserve-3d',
        perspective: '1000px',
      }}
    >
      {/* Holographic shimmer effect */}
      <div className="absolute inset-0 rounded-3xl bg-gradient-to-br from-white/5 to-transparent opacity-0 transition-opacity duration-500 hover:opacity-100" />
      
      {/* Icon container */}
      <motion.div
        className="relative flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-500/20 to-purple-500/20"
        whileHover={{ rotate: 12, scale: 1.1 }}
        transition={{ type: "spring", stiffness: 300 }}
      >
        <Icon className="h-7 w-7 text-indigo-300" />
        
        {/* Icon glow */}
        <div className="absolute inset-0 rounded-2xl bg-indigo-500/10 blur-md" />
      </motion.div>
      
      {/* Text */}
      <div className="relative z-10">
        <h3 className="text-sm font-semibold text-white">{title}</h3>
        <p className="mt-1 text-xs text-slate-400">{description}</p>
      </div>
      
      {/* Corner accents */}
      <div className="absolute left-2 top-2 h-1.5 w-1.5 rounded-full bg-indigo-400/40" />
      <div className="absolute right-2 top-2 h-1.5 w-1.5 rounded-full bg-purple-400/40" />
      <div className="absolute bottom-2 left-2 h-1.5 w-1.5 rounded-full bg-pink-400/40" />
    </motion.div>
  );
}