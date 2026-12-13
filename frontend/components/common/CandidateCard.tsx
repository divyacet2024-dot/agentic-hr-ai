'use client';

import { motion } from 'framer-motion';
import { 
  Mail, 
  Phone, 
  MapPin, 
  Briefcase, 
  GraduationCap, 
  Star, 
  TrendingUp,
  Award,
  ChevronRight,
  CheckCircle2,
  Clock
} from 'lucide-react';
import { cn } from '@/lib/utils';

export interface Candidate {
  id: string;
  name: string;
  email: string;
  phone?: string;
  location?: string;
  role: string;
  experience: string;
  education?: string;
  aiScore: number;
  semanticScore?: number;
  skills: string[];
  status: 'new' | 'shortlisted' | 'interviewed' | 'hired' | 'rejected';
  avatarUrl?: string;
}

interface CandidateCardProps {
  candidate: Candidate;
  onClick?: () => void;
  variant?: 'compact' | 'expanded';
  showActions?: boolean;
}

const statusConfig = {
  new: { color: 'bg-slate-500/20 text-slate-300', label: 'New' },
  shortlisted: { color: 'bg-emerald-500/20 text-emerald-300', label: 'Shortlisted' },
  interviewed: { color: 'bg-blue-500/20 text-blue-300', label: 'Interviewed' },
  hired: { color: 'bg-purple-500/20 text-purple-300', label: 'Hired' },
  rejected: { color: 'bg-red-500/20 text-red-300', label: 'Rejected' },
};

const scoreColor = (score: number) => {
  if (score >= 90) return 'text-emerald-400';
  if (score >= 75) return 'text-indigo-400';
  if (score >= 60) return 'text-amber-400';
  return 'text-slate-400';
};

const scoreBg = (score: number) => {
  if (score >= 90) return 'bg-emerald-500/10 border-emerald-500/20';
  if (score >= 75) return 'bg-indigo-500/10 border-indigo-500/20';
  if (score >= 60) return 'bg-amber-500/10 border-amber-500/20';
  return 'bg-slate-500/10 border-slate-500/20';
};

export default function CandidateCard({ 
  candidate, 
  onClick, 
  variant = 'expanded',
  showActions = false 
}: CandidateCardProps) {
  const status = statusConfig[candidate.status];
  
  const card = (
    <motion.div
      layout
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -20 }}
      whileHover={{ y: -2, transition: { duration: 0.2 } }}
      className={cn(
        'group relative overflow-hidden rounded-3xl border bg-slate-900/60 backdrop-blur-xl transition-all duration-300',
        variant === 'expanded' 
          ? 'border-white/10 p-6 hover:border-indigo-500/30 hover:shadow-lg hover:shadow-indigo-500/10' 
          : 'border-white/5 p-4 hover:border-white/10'
      )}
    >
      {/* Gradient accent */}
      <div className="absolute -right-20 -top-20 h-40 w-40 rounded-full bg-gradient-to-br from-indigo-500/10 to-purple-500/10 blur-2xl transition-opacity group-hover:opacity-100 opacity-0" />
      
      <div className="relative">
        {/* Header */}
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-4">
            {/* Avatar */}
            <div className={cn(
              'relative flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl font-semibold',
              variant === 'expanded' 
                ? 'bg-gradient-to-br from-indigo-500 to-purple-600 text-white text-xl' 
                : 'bg-gradient-to-br from-indigo-500/80 to-purple-600/80 text-white text-lg'
            )}>
              {candidate.avatarUrl ? (
                <img src={candidate.avatarUrl} alt={candidate.name} className="h-full w-full rounded-2xl object-cover" />
              ) : (
                candidate.name.split(' ').map(n => n[0]).join('').slice(0, 2).toUpperCase()
              )}
              {candidate.status === 'hired' && (
                <div className="absolute -right-1 -top-1 rounded-full bg-emerald-500 p-0.5">
                  <CheckCircle2 className="h-3 w-3 text-white" />
                </div>
              )}
            </div>
            
            <div>
              <h3 className="font-semibold text-white">{candidate.name}</h3>
              <p className="text-sm text-slate-400">{candidate.role}</p>
              <div className="mt-1.5 flex items-center gap-2">
                <span className={cn('rounded-full px-2 py-0.5 text-xs font-medium', status.color)}>
                  {status.label}
                </span>
                {candidate.experience && (
                  <span className="text-xs text-slate-500">{candidate.experience}</span>
                )}
              </div>
            </div>
          </div>
          
          {/* AI Score Badge */}
          <div className={cn(
            'flex flex-col items-end rounded-2xl border p-3',
            scoreBg(candidate.aiScore)
          )}>
            <div className={cn('text-2xl font-bold', scoreColor(candidate.aiScore))}>
              {candidate.aiScore}%
            </div>
            <div className="text-[10px] uppercase tracking-wider text-slate-500">AI Score</div>
          </div>
        </div>
        
        {/* Expanded details */}
        {variant === 'expanded' && (
          <div className="mt-5 space-y-4">
            {/* Info grid */}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <InfoItem icon={Mail} label="Email" value={candidate.email} />
              {candidate.phone && <InfoItem icon={Phone} label="Phone" value={candidate.phone} />}
              {candidate.location && <InfoItem icon={MapPin} label="Location" value={candidate.location} />}
              {candidate.education && <InfoItem icon={GraduationCap} label="Education" value={candidate.education} />}
            </div>
            
            {/* Skills */}
            <div>
              <p className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-500">Skills</p>
              <div className="flex flex-wrap gap-1.5">
                {candidate.skills.slice(0, 6).map((skill) => (
                  <span
                    key={skill}
                    className="rounded-full bg-slate-800/50 px-3 py-1 text-xs text-slate-300"
                  >
                    {skill}
                  </span>
                ))}
                {candidate.skills.length > 6 && (
                  <span className="rounded-full bg-slate-800/50 px-3 py-1 text-xs text-slate-500">
                    +{candidate.skills.length - 6} more
                  </span>
                )}
              </div>
            </div>
            
            {/* Semantic score if available */}
            {candidate.semanticScore !== undefined && (
              <div className="flex items-center gap-4 rounded-2xl border border-white/5 bg-white/5 p-3">
                <div className="flex items-center gap-2">
                  <TrendingUp className="h-4 w-4 text-indigo-400" />
                  <span className="text-xs text-slate-400">Semantic Match</span>
                </div>
                <div className="ml-auto flex items-center gap-2">
                  <div className="h-1.5 w-24 overflow-hidden rounded-full bg-slate-800">
                    <div 
                      className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-purple-500"
                      style={{ width: `${candidate.semanticScore}%` }}
                    />
                  </div>
                  <span className="text-sm font-medium text-indigo-300">{candidate.semanticScore}%</span>
                </div>
              </div>
            )}
          </div>
        )}
        
        {/* Actions */}
        {showActions && (
          <div className="mt-4 flex items-center justify-end gap-2 border-t border-white/5 pt-4">
            <motion.button
              whileHover={{ scale: 1.05 }}
              whileTap={{ scale: 0.95 }}
              className="rounded-xl border border-white/10 bg-white/5 px-4 py-2 text-sm text-slate-300 transition-colors hover:border-white/20 hover:bg-white/10"
            >
              View Profile
            </motion.button>
            <motion.button
              whileHover={{ scale: 1.05 }}
              whileTap={{ scale: 0.95 }}
              className="rounded-xl bg-gradient-to-r from-indigo-500 to-purple-600 px-4 py-2 text-sm font-medium text-white shadow-lg shadow-indigo-500/25 transition-all hover:shadow-indigo-500/40"
            >
              Shortlist
            </motion.button>
          </div>
        )}
        
        {/* Click handler */}
        {onClick && (
          <button
            onClick={onClick}
            className="absolute inset-0 z-10"
            aria-label={`View ${candidate.name}'s profile`}
          />
        )}
        
        {/* Arrow indicator for clickable cards */}
        {onClick && (
          <ChevronRight className="absolute right-4 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-600 opacity-0 transition-all group-hover:opacity-100 group-hover:translate-x-1" />
        )}
      </div>
    </motion.div>
  );
  
  return card;
}

function InfoItem({ icon: Icon, label, value }: { icon: any, label: string, value: string }) {
  return (
    <div className="flex items-center gap-2">
      <Icon className="h-4 w-4 shrink-0 text-slate-500" />
      <div>
        <p className="text-[10px] uppercase tracking-wider text-slate-500">{label}</p>
        <p className="truncate text-sm text-slate-300" title={value}>{value}</p>
      </div>
    </div>
  );
}

// Compact list item version
export function CandidateListItem({ candidate, onClick }: { candidate: Candidate; onClick?: () => void }) {
  return (
    <CandidateCard candidate={candidate} onClick={onClick} variant="compact" />
  );
}