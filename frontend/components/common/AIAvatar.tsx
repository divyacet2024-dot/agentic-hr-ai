'use client';

import { motion } from 'framer-motion';
import { Sparkles, Cpu, BrainCircuit } from 'lucide-react';

interface AIAvatarProps {
  state: 'idle' | 'walking' | 'arrived' | 'verifying' | 'verified';
  onAnimationComplete?: () => void;
}

export default function AIAvatar({ state, onAnimationComplete }: AIAvatarProps) {
  return (
    <motion.div
      initial={{ x: -400, opacity: 0 }}
      animate={{ 
        x: state !== 'idle' ? 0 : -400, 
        opacity: state !== 'idle' ? 1 : 0 
      }}
      transition={{ 
        duration: 2, 
        ease: "easeOut",
        delay: 0.5
      }}
      onAnimationComplete={onAnimationComplete}
      className="relative flex flex-col items-center"
    >
      {/* Glow effect */}
      <div className="absolute inset-0 rounded-full bg-gradient-to-r from-indigo-500/30 to-purple-500/30 blur-3xl" />
      
      {/* Avatar body */}
      <motion.div
        className="relative z-10 flex h-32 w-32 items-center justify-center rounded-full bg-gradient-to-br from-indigo-500 via-purple-500 to-pink-500 shadow-2xl shadow-indigo-500/50"
        animate={{
          scale: state === 'verifying' ? [1, 1.1, 1] : 1,
          boxShadow: state === 'verified' 
            ? ['0 0 30px rgba(16, 185, 129, 0.5)', '0 0 60px rgba(16, 185, 129, 0.3)', '0 0 30px rgba(16, 185, 129, 0.5)']
            : ['0 0 20px rgba(99, 102, 241, 0.5)', '0 0 40px rgba(168, 85, 247, 0.3)', '0 0 20px rgba(99, 102, 241, 0.5)'],
        }}
        transition={{ duration: 2, repeat: Infinity }}
      >
        {/* Inner ring */}
        <div className="absolute inset-2 rounded-full border-2 border-white/20" />
        
        {/* Icon */}
        <div className="relative z-10">
          {state === 'verified' ? (
            <motion.div
              initial={{ scale: 0 }}
              animate={{ scale: 1 }}
              className="rounded-full bg-emerald-500 p-3"
            >
              <Sparkles className="h-8 w-8 text-white" />
            </motion.div>
          ) : state === 'verifying' ? (
            <motion.div
              animate={{ rotate: 360 }}
              transition={{ duration: 2, repeat: Infinity, ease: "linear" }}
            >
              <Cpu className="h-8 w-8 text-white" />
            </motion.div>
          ) : (
            <BrainCircuit className="h-8 w-8 text-white" />
          )}
        </div>
        
        {/* Orbiting particles */}
        {state !== 'idle' && (
          <div className="absolute inset-0">
            {[0, 120, 240].map((delay, i) => (
              <motion.div
                key={i}
                className="absolute h-2 w-2 rounded-full bg-white/60"
                style={{ top: '50%', left: '50%' }}
                animate={{
                  rotate: 360,
                  x: [0, 60, 0],
                  y: [0, -30, 0],
                }}
                transition={{
                  duration: 3,
                  repeat: Infinity,
                  delay: delay * 0.01,
                  ease: "easeInOut",
                }}
              />
            ))}
          </div>
        )}
      </motion.div>
      
      {/* Label */}
      <motion.p
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: state !== 'idle' ? 1 : 0, y: 0 }}
        transition={{ delay: 1.5 }}
        className="mt-4 text-sm font-medium text-slate-300"
      >
        {state === 'verified' ? 'Identity Verified' : 'RecruitAI Assistant'}
      </motion.p>
    </motion.div>
  );
}