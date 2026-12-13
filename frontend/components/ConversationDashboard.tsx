'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Loader2, Send, Sparkles } from 'lucide-react';
import ChatMessage from './ChatMessage';
import HiringPlanCard from './HiringPlanCard';
import PlanTimeline from './PlanTimeline';
import VoiceAssistantWidget from './VoiceAssistantWidget';
import { ConversationManager, ManagerTurn } from '../conversation/ConversationManager';
import { ConversationStage } from '../conversation/ConversationManager';
import { detectIntent, IntentType, isInformationalQuery } from '../conversation/IntentDetector';
import { extractEntities, HiringEntities } from '../conversation/EntityExtractor';
import { workflowManager, WorkflowState } from '../conversation/WorkflowManager';
import WorkflowProgress from './WorkflowProgress';
import { VoiceConversationController } from '../voice/VoiceConversationController';
import { voiceManager } from '../voice/VoiceManager';
import { useAuth } from '../contexts/AuthContext';
import AppShell from './layout/AppShell';
import GlassCard from './common/GlassCard';
import MotionReveal from './common/MotionReveal';
import AITypingIndicator from './common/AITypingIndicator';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { chatService } from '../conversation/ChatService';
import type { GeminiResponse } from '../conversation/ChatService';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// Derive a minimal skill set from a job role for the backend matching agent.
const ROLE_SKILL_MAP: Record<string, string[]> = {
  'AI Engineer': ['AI', 'Machine Learning', 'Python', 'Deep Learning'],
  'ML Engineer': ['Machine Learning', 'Python', 'TensorFlow', 'Data'],
  'Data Scientist': ['Python', 'Statistics', 'Machine Learning', 'SQL'],
  'Frontend Developer': ['JavaScript', 'React', 'TypeScript', 'HTML', 'CSS'],
  'Backend Developer': ['Python', 'Node.js', 'APIs', 'Databases'],
  'Full Stack Developer': ['JavaScript', 'React', 'Node.js', 'Python', 'APIs'],
  'DevOps Engineer': ['AWS', 'Docker', 'Kubernetes', 'CI/CD'],
  'Software Engineer': ['Python', 'Java', 'Data Structures', 'APIs'],
  'Java Developer': ['Java', 'Spring', 'SQL', 'Microservices'],
  'Python Developer': ['Python', 'Django', 'Flask', 'SQL'],
  'React Developer': ['JavaScript', 'React', 'TypeScript', 'Redux'],
  'Node Developer': ['Node.js', 'JavaScript', 'Express', 'APIs'],
  'Cyber Security Engineer': ['Security', 'Network', 'Penetration Testing', 'Compliance'],
};

const deriveSkillsFromRole = (role: string): string[] => {
  const normalized = role.trim().toLowerCase();
  for (const [key, skills] of Object.entries(ROLE_SKILL_MAP)) {
    if (normalized.includes(key.toLowerCase())) {
      return skills;
    }
  }
  return [role];
};

type ChatMessageItem = { role: 'assistant' | 'user'; text: string };

const initialMessages: ChatMessageItem[] = [];

function shouldUseHostedConversation(_message: string, _stage: ConversationStage): boolean {
  return true;
}

function isProviderUnavailable(response: GeminiResponse): boolean {
  return response.isUnavailable === true;
}

function hiringRequestFromMemory(memory: HiringEntities, message: string) {
  const extracted = extractEntities(message);
  const intent = detectIntent(message);
  return {
    role: extracted.role ?? memory.role ?? undefined,
    skills: extracted.skills.length ? extracted.skills : memory.skills,
    experience: extracted.experience ?? memory.experience ?? undefined,
    location: extracted.location ?? memory.location ?? undefined,
    headcount: extracted.openings ?? memory.openings ?? undefined,
    ...(intent === IntentType.RECRUIT ? { active: true } : {}),
  };
}

export default function ConversationDashboard() {
  const { user } = useAuth();

  // Single manager instance reused for the lifetime of the component.
  const managerRef = useRef<ConversationManager | null>(null);
  if (!managerRef.current) {
    managerRef.current = new ConversationManager();
  }
  const manager = managerRef.current;

  // Keep the latest visible dialogue available to voice turns without recreating
  // the controller or losing its listening state.
  const messagesRef = useRef<ChatMessageItem[]>(initialMessages);
  const voiceAssistantRef = useRef<{
    process: (message: string) => Promise<ManagerTurn> | ManagerTurn;
    setUserName: (name: string | null) => void;
    setUserId: (userId: string | null) => void;
    clearHistory: () => void;
  } | null>(null);
  if (!voiceAssistantRef.current) {
    voiceAssistantRef.current = {
      process: async (message) => {
        const stage = manager.getState().stage;
        if (!shouldUseHostedConversation(message, stage)) return manager.process(message);
        const context = JSON.stringify({
          stage,
          recruitment: manager.getState().memory,
          candidate: manager.getState().candidate,
          recentConversation: messagesRef.current.slice(-5).map(({ role, text }) => ({ role, text: text.slice(0, 500) })),
        }).slice(0, 12000);
        const state = manager.getState();
        const response = await chatService.chat(message, context, true, hiringRequestFromMemory(state.memory, message));
        if (response.error) {
          if (!isProviderUnavailable(response)) {
            return { ...state, text: response.error, intent: IntentType.UNKNOWN, isComplete: false, nextField: null };
          }
          const fallback = manager.process(message);
          return { ...fallback, text: `${fallback.text}\n\nAI service unavailable` };
        }
        return {
          text: response.text || 'AI service unavailable',
          stage: state.stage,
          intent: IntentType.UNKNOWN,
          memory: state.memory,
          isComplete: false,
          nextField: null,
          candidate: state.candidate,
        };
      },
      setUserName: (name) => chatService.setUserName(name),
      setUserId: (userId) => chatService.setUserId(userId),
      clearHistory: () => chatService.clearHistory(),
    };
  }
  const voiceControllerRef = useRef<VoiceConversationController<ManagerTurn> | null>(null);
  if (!voiceControllerRef.current) {
    voiceControllerRef.current = new VoiceConversationController<ManagerTurn>(voiceAssistantRef.current, voiceManager);
  }
  const voiceController = voiceControllerRef.current;

  const [messages, setMessages] = useState<ChatMessageItem[]>(initialMessages);
  messagesRef.current = messages;
  const [inputValue, setInputValue] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [isPlanning, setIsPlanning] = useState(false);
  const [planStep, setPlanStep] = useState(0);
  const [hiringData, setHiringData] = useState({
    role: '',
    experience: '',
    location: '',
    cgpa: '',
    openings: '',
    workMode: '',
  });
  const [isPlanReady, setIsPlanReady] = useState(false);
  const [workflowState, setWorkflowState] = useState<WorkflowState>(workflowManager.getState());
  const scrollRef = useRef<HTMLDivElement | null>(null);

  // Wire the authenticated user's identity into the voice controller so the
  // assistant never assumes a hardcoded name like "Priya".
  useEffect(() => {
    chatService.setUserId(user?.user_id ?? null);
    if (user?.name) {
      voiceController.setUserName(user.name.split(' ')[0]);
    }
  }, [user, voiceController]);

  useEffect(() => {
    const unsub = workflowManager.subscribe(setWorkflowState);
    return unsub;
  }, []);

  // Auto-scroll to bottom on new messages.
  useEffect(() => {
    scrollRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const activeRequest = useMemo(() => {
    return planStep > 0 || isPlanning;
  }, [isPlanning, planStep]);

  const addMessage = (message: ChatMessageItem) => {
    setMessages((prev) => [...prev, message]);
  };

  const syncHiringData = (memory: HiringEntities) => {
    setHiringData({
      role: memory.role ?? '',
      experience: memory.experience ?? '',
      location: memory.location ?? '',
      cgpa: memory.cgpa ?? '',
      openings: memory.openings?.toString() ?? '',
      workMode: memory.workMode ?? '',
    });
  };

  const startWorkflow = useCallback(async (memory: HiringEntities) => {
    const role = memory.role ?? 'Software Engineer';
    const skills = deriveSkillsFromRole(role);
    await workflowManager.startWorkflow(API_BASE_URL, {
      job_role: role,
      required_skills: skills,
      minimum_cgpa: memory.cgpa ? Number(memory.cgpa) : undefined,
      education: '',
      location: memory.location ?? '',
      experience: memory.experience ?? '',
    });
  }, []);

  const startPlanningSequence = useCallback(
    (initialTurn: ManagerTurn) => {
      setIsPlanning(true);
      setPlanStep(0);
      addMessage({ role: 'assistant', text: 'Thinking...' });
      setTimeout(() => {
        addMessage({ role: 'assistant', text: 'Intent detected:\nHiring Request' });
        setPlanStep(1);
        setTimeout(() => {
          addMessage({ role: 'assistant', text: 'Planning recruitment workflow...' });
          setTimeout(() => {
            setPlanStep(2);
            syncHiringData(initialTurn.memory);
            addMessage({ role: 'assistant', text: initialTurn.text });
          }, 900);
        }, 900);
      }, 900);
    },
    []
  );

  // Shared turn application used by BOTH text and voice so they follow the
  // exact same pipeline (no duplicate business logic).
  const applyTurn = useCallback(
    (turn: ManagerTurn) => {
      syncHiringData(turn.memory);

      // Start the planning sequence when a recruitment request begins.
      if (!activeRequest && turn.intent === IntentType.RECRUIT) {
        startPlanningSequence(turn);
        return;
      }

      // While collecting a hiring brief, drive the workflow forward.
      if (turn.stage === ConversationStage.COLLECTING) {
        setPlanStep(2);
        addMessage({ role: 'assistant', text: turn.text });
        return;
      }

      // When the brief completes, show the plan card and start the workflow.
      if (turn.isComplete && turn.intent === IntentType.RECRUIT) {
        setIsPlanReady(true);
        setPlanStep(3);
        addMessage({ role: 'assistant', text: turn.text });
        void startWorkflow(turn.memory);
        return;
      }

      addMessage({ role: 'assistant', text: turn.text });
    },
    [activeRequest, startWorkflow, startPlanningSequence]
  );

  // Wire voice turns through the SAME pipeline as typed text.
  useEffect(() => {
    const unsubTurn = voiceController.onTurn((turn, transcript) => {
      if (transcript) {
        addMessage({ role: 'user', text: transcript });
      }
      applyTurn(turn);
    });
    return () => {
      unsubTurn();
    };
  }, [voiceController, applyTurn]);

  const handleUserSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = inputValue.trim();
    if (!trimmed || isSending) return;

    addMessage({ role: 'user', text: trimmed });
    setInputValue('');
    setIsSending(true);
    try {
      const stage = manager.getState().stage;
      const state = manager.getState();
      if (shouldUseHostedConversation(trimmed, stage)) {
        const context = JSON.stringify({
          stage,
          recruitment: state.memory,
          recentConversation: messagesRef.current.slice(-5).map(({ role, text }) => ({ role, text: text.slice(0, 500) })),
        }).slice(0, 12000);
        const response = await chatService.chat(trimmed, context, true, hiringRequestFromMemory(state.memory, trimmed));
        if (response.error) {
          if (!isProviderUnavailable(response)) {
            addMessage({ role: 'assistant', text: response.error });
          } else {
            const turn = manager.process(trimmed);
            applyTurn({ ...turn, text: `${turn.text}\n\nAI service unavailable` });
          }
        } else {
          addMessage({ role: 'assistant', text: response.text || 'AI service unavailable' });
        }
      }
    } catch (error) {
      addMessage({
        role: 'assistant',
        text: error instanceof Error
          ? `I couldn't reach the assistant: ${error.message}`
          : "I couldn't reach the assistant. Please try again.",
      });
    } finally {
      setIsSending(false);
    }
  };

  const handleConfirmWorkflow = useCallback(
    (payload: {
      candidate_emails: string[];
      candidate_phones: { name: string; phone: string }[];
      interview_date: string;
      interview_time: string;
      meeting_link: string;
      job_title: string;
    }) => {
      void workflowManager.confirmAndExecute(API_BASE_URL, payload);
    },
    []
  );

  const handleResetWorkflow = useCallback(() => {
    workflowManager.reset();
    setIsPlanReady(false);
    setPlanStep(0);
  }, []);

  return (
    <AppShell>
      <div className="mx-auto flex max-w-[1400px] flex-col gap-6 px-4 py-6 sm:px-6 lg:px-8">
        {/* Header */}
        <MotionReveal>
          <GlassCard className="flex flex-col gap-4 p-6 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-sm uppercase tracking-[0.24em] text-primary-300/80">RecruitAI OS</p>
              <h1 className="mt-2 text-3xl font-semibold text-white sm:text-4xl">Conversation Engine</h1>
              <p className="mt-2 max-w-2xl text-sm leading-7 text-slate-400">
                An HR planner that detects hiring requests, collects missing details one at a time, and prepares a confirmation-ready hiring workflow.
              </p>
            </div>
            <div className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-slate-950/50 px-4 py-2 text-sm text-slate-300">
              <Sparkles className="h-4 w-4 text-accent-300" />
              Voice Enabled
            </div>
          </GlassCard>
        </MotionReveal>

        {/* Voice orb control */}
        <MotionReveal delay={0.05}>
          <VoiceAssistantWidget controller={voiceController} />
        </MotionReveal>

        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
          {/* Chat column */}
          <section className="flex min-h-[480px] flex-col">
            <GlassCard className="flex flex-1 flex-col p-6">
              <div className="flex-1 space-y-4 overflow-y-auto pr-1">
                {messages.map((message, index) => (
                  <ChatMessage key={`${index}-${message.text}`} message={message} />
                ))}
                {isPlanning && <AITypingIndicator label="RecruitAI is planning..." />}
                <div ref={scrollRef} />
              </div>

              {/* Composer */}
              <form onSubmit={handleUserSubmit} className="mt-6 flex items-center gap-3">
                <Input
                  value={inputValue}
                  onChange={(event) => setInputValue(event.target.value)}
                  placeholder={activeRequest ? 'Answer the prompt or add context...' : 'Ask RecruitAI about hiring or recruiting...'}
                  className="h-12 flex-1 rounded-2xl border-white/10 bg-slate-950/60 px-5"
                  aria-label="Send a message"
                />
                <Button type="submit" size="icon" className="h-12 w-12 rounded-2xl" aria-label={isSending ? "RecruitAI is responding" : "Send"} disabled={isSending}>
                  {isSending ? <Loader2 className="h-5 w-5 animate-spin" /> : <Send className="h-5 w-5" />}
                </Button>
              </form>
            </GlassCard>
          </section>

          {/* Side column */}
          <aside className="space-y-6">
            <MotionReveal delay={0.05}>
              <GlassCard className="p-6">
                <p className="text-sm uppercase tracking-[0.2em] text-primary-300/80">Quick start</p>
                <h2 className="mt-2 text-xl font-semibold text-white">Assistant prompt</h2>
                <p className="mt-3 text-sm leading-7 text-slate-400">
                  Send a hiring request like "I need to hire a product manager for our Bangalore office" and the assistant will guide you through planning.
                </p>
              </GlassCard>
            </MotionReveal>

            <MotionReveal delay={0.1}>
              <PlanTimeline currentStep={planStep} />
            </MotionReveal>

            {activeRequest && !isPlanReady && (
              <MotionReveal delay={0.05}>
                <GlassCard className="p-6">
                  <p className="text-sm uppercase tracking-[0.2em] text-primary-300/80">Next question</p>
                  <p className="mt-3 text-lg font-semibold text-white">
                    {manager.getState().memory.role
                      ? 'Continue adding details or confirm the plan.'
                      : 'What role are you hiring for?'}
                  </p>
                </GlassCard>
              </MotionReveal>
            )}

            {isPlanReady && <HiringPlanCard plan={hiringData} />}

            {(workflowState.phase !== 'idle' || isPlanReady) && (
              <WorkflowProgress
                onConfirm={handleConfirmWorkflow}
                onReset={handleResetWorkflow}
                jobTitle={hiringData.role || 'Software Engineer'}
              />
            )}
          </aside>
        </div>
      </div>
    </AppShell>
  );
}
