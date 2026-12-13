'use client';

import { motion, AnimatePresence } from 'framer-motion';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Mic, MicOff, Volume2, VolumeX, Sparkles } from 'lucide-react';
import { cn } from '@/lib/utils';

interface VoiceOrbState {
  status: 'idle' | 'listening' | 'processing' | 'speaking' | 'error';
  transcript?: string;
  error?: string;
}

interface AnimatedVoiceOrbProps {
  state: VoiceOrbState;
  onToggle?: () => void;
  disabled?: boolean;
  size?: 'sm' | 'md' | 'lg';
}

const sizeVariants = {
  sm: { orb: 'w-16 h-16', container: 'w-24 h-24' },
  md: { orb: 'w-24 h-24', container: 'w-36 h-36' },
  lg: { orb: 'w-32 h-32', container: 'w-48 h-48' },
};

export default function AnimatedVoiceOrb({ 
  state, 
  onToggle, 
  disabled = false,
  size = 'md' 
}: AnimatedVoiceOrbProps) {
  const variant = sizeVariants[size];
  const isActive = state.status !== 'idle';
  
  // Generate random particles for the orb effect
  const particles = Array.from({ length: 12 }, (_, i) => ({
    id: i,
    angle: (i / 12) * 360,
    delay: i * 0.1,
    size: Math.random() * 4 + 2,
  }));

  return (
    <div className="relative flex flex-col items-center">
      {/* Main orb container */}
      <motion.button
        onClick={onToggle}
        disabled={disabled}
        className={cn(
          'relative flex items-center justify-center rounded-full transition-all duration-500',
          variant.container,
          disabled ? 'cursor-not-allowed opacity-50' : 'cursor-pointer',
          isActive 
            ? 'bg-gradient-to-br from-indigo-500/20 to-purple-600/20 shadow-2xl shadow-indigo-500/30' 
            : 'bg-slate-800/30 hover:bg-slate-800/50'
        )}
        whileHover={!disabled ? { scale: 1.05 } : undefined}
        whileTap={!disabled ? { scale: 0.95 } : undefined}
      >
        {/* Outer glow rings */}
        <AnimatePresence>
          {isActive && (
            <>
              {/* Pulsing outer ring */}
              <motion.div
                initial={{ opacity: 0, scale: 0.8 }}
                animate={{ opacity: [0.3, 0.6, 0.3], scale: [0.8, 1.2, 0.8] }}
                exit={{ opacity: 0, scale: 0.8 }}
                transition={{ duration: 2, repeat: Infinity }}
                className={cn(
                  'absolute rounded-full border-2 border-indigo-400/30',
                  variant.container
                )}
              />
              
              {/* Secondary ring */}
              <motion.div
                initial={{ opacity: 0, scale: 0.6 }}
                animate={{ opacity: [0.2, 0.4, 0.2], scale: [0.6, 1.4, 0.6] }}
                exit={{ opacity: 0, scale: 0.6 }}
                transition={{ duration: 2.5, repeat: Infinity, delay: 0.5 }}
                className={cn(
                  'absolute rounded-full border border-purple-400/20',
                  variant.container
                )}
              />
            </>
          )}
        </AnimatePresence>

        {/* Particle ring */}
        <AnimatePresence>
          {isActive && (
            <div className={cn('absolute', variant.container)}>
              {particles.map((particle) => (
                <motion.div
                  key={particle.id}
                  initial={{ opacity: 0 }}
                  animate={{ opacity: [0.3, 0.8, 0.3] }}
                  exit={{ opacity: 0 }}
                  transition={{ 
                    duration: 1.5, 
                    repeat: Infinity, 
                    delay: particle.delay,
                    ease: 'easeInOut'
                  }}
                  className="absolute"
                  style={{
                    transform: `rotate(${particle.angle}deg) translateY(-${parseInt(variant.container.split(' ')[0].slice(1)) / 2 - 8}px)`,
                  }}
                >
                  <div 
                    className={cn(
                      'rounded-full bg-gradient-to-br from-indigo-300 to-purple-400',
                      particle.size <= 3 ? 'w-1 h-1' : 'w-1.5 h-1.5'
                    )}
                  />
                </motion.div>
              ))}
            </div>
          )}
        </AnimatePresence>

        {/* Core orb */}
        <motion.div
          className={cn(
            'relative flex items-center justify-center rounded-full',
            variant.orb,
            state.status === 'error'
              ? 'bg-gradient-to-br from-red-500 to-red-600'
              : isActive
              ? 'bg-gradient-to-br from-indigo-500 via-purple-500 to-pink-500'
              : 'bg-gradient-to-br from-slate-600 to-slate-700'
          )}
          animate={{
            scale: isActive ? [1, 1.05, 1] : 1,
            boxShadow: isActive
              ? [
                  '0 0 20px rgba(99, 102, 241, 0.3)',
                  '0 0 40px rgba(168, 85, 247, 0.4)',
                  '0 0 20px rgba(99, 102, 241, 0.3)',
                ]
              : '0 0 10px rgba(0, 0, 0, 0.2)',
          }}
          transition={{
            duration: 2,
            repeat: Infinity,
            ease: 'easeInOut',
          }}
        >
          {/* Inner glow */}
          <div className="absolute inset-2 rounded-full bg-white/10 blur-sm" />
          
          {/* Icon */}
          <span className="relative z-10">
            {state.status === 'listening' && <Mic className="h-8 w-8 text-white" />}
            {state.status === 'processing' && (
              <motion.div
                animate={{ rotate: 360 }}
                transition={{ duration: 1, repeat: Infinity, ease: 'linear' }}
              >
                <Sparkles className="h-8 w-8 text-white" />
              </motion.div>
            )}
            {state.status === 'speaking' && <Volume2 className="h-8 w-8 text-white" />}
            {state.status === 'error' && <MicOff className="h-8 w-8 text-white" />}
            {state.status === 'idle' && <Mic className="h-8 w-8 text-slate-300" />}
          </span>
        </motion.div>
      </motion.button>

      {/* Status label */}
      <motion.div 
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        className="mt-4 text-center"
      >
        <p className="text-sm font-medium text-white">
          {state.status === 'idle' && 'Tap to speak'}
          {state.status === 'listening' && 'Listening...'}
          {state.status === 'processing' && 'Processing...'}
          {state.status === 'speaking' && 'Speaking...'}
          {state.status === 'error' && 'Error'}
        </p>
        {state.transcript && (
          <motion.p 
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="mt-1 max-w-xs text-xs text-slate-400"
          >
            {state.transcript}
          </motion.p>
        )}
        {state.error && (
          <motion.p 
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="mt-1 text-xs text-red-400"
          >
            {state.error}
          </motion.p>
        )}
      </motion.div>
    </div>
  );
}

// Mini orb for inline use
export function VoiceOrbMini({ active }: { active: boolean }) {
  return (
    <div className={cn(
      'relative flex h-3 w-3 items-center justify-center rounded-full',
      active ? 'bg-indigo-500' : 'bg-slate-600'
    )}>
      {active && (
        <>
          <motion.div
            className="absolute h-full w-full rounded-full bg-indigo-400"
            animate={{
              scale: [1, 2, 1],
              opacity: [0.5, 0, 0.5],
            }}
            transition={{
              duration: 1.5,
              repeat: Infinity,
              ease: 'easeInOut',
            }}
          />
          <motion.div
            className="absolute h-full w-full rounded-full bg-purple-400"
            animate={{
              scale: [1, 1.5, 1],
              opacity: [0.3, 0, 0.3],
            }}
            transition={{
              duration: 2,
              repeat: Infinity,
              ease: 'easeInOut',
              delay: 0.5,
            }}
          />
        </>
      )}
      <div className="h-1.5 w-1.5 rounded-full bg-white" />
    </div>
  );
}