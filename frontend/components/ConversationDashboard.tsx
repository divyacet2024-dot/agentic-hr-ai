'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import ChatMessage from './ChatMessage';
import HiringPlanCard from './HiringPlanCard';
import PlanTimeline from './PlanTimeline';
import VoiceAssistantWidget from './VoiceAssistantWidget';
import { ConversationManager, ManagerTurn } from '../conversation/ConversationManager';
import { ConversationStage } from '../conversation/ConversationManager';
import { IntentType } from '../conversation/IntentDetector';
import { HiringEntities } from '../conversation/EntityExtractor';
import { workflowManager, WorkflowState } from '../conversation/WorkflowManager';
import WorkflowProgress from './WorkflowProgress';
import { VoiceConversationController } from '../voice/VoiceConversationController';
import { voiceManager } from '../voice/VoiceManager';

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

const defaultAssistantIntro: ChatMessageItem = {
  role: 'assistant',
  text: 'Hello Priya 👋\n\nI am RecruitAI.\n\nHow can I help you today?',
};

const initialMessages: ChatMessageItem[] = [defaultAssistantIntro];

export default function ConversationDashboard() {
  // Single manager instance reused for the lifetime of the component.
  const managerRef = useRef<ConversationManager | null>(null);
  if (!managerRef.current) {
    managerRef.current = new ConversationManager();
  }
  const manager = managerRef.current;

  // Voice controller created once, reusing the SAME ConversationManager so
  // voice and text share the exact same conversation state.
  const voiceControllerRef = useRef<VoiceConversationController | null>(null);
  if (!voiceControllerRef.current) {
    voiceControllerRef.current = new VoiceConversationController(manager, voiceManager);
  }
  const voiceController = voiceControllerRef.current;

  const [messages, setMessages] = useState<ChatMessageItem[]>(initialMessages);
  const [inputValue, setInputValue] = useState('');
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

  useEffect(() => {
    const unsub = workflowManager.subscribe(setWorkflowState);
    return unsub;
  }, []);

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
    (userText: string) => {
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
            // Re-run the last message so the manager emits the first question.
            const turn = manager.process(userText);
            syncHiringData(turn.memory);
            addMessage({ role: 'assistant', text: turn.text });
          }, 900);
        }, 900);
      }, 900);
    },
    [manager]
  );

  // Shared turn application used by BOTH text and voice so they follow the
  // exact same pipeline (no duplicate business logic).
  const applyTurn = useCallback(
    (turn: ManagerTurn, userText: string) => {
      syncHiringData(turn.memory);

      // Start the planning sequence when a recruitment request begins.
      if (!activeRequest && turn.intent === IntentType.RECRUIT) {
        startPlanningSequence(userText);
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

      // Greeting / other intents.
      addMessage({ role: 'assistant', text: turn.text });
    },
    [activeRequest, startWorkflow, startPlanningSequence]
  );

  // Wire voice turns through the SAME pipeline as typed text.
  // The controller already runs manager.process() and emits the turn, so we
  // only drive the UI here (no re-processing, no duplicate business logic).
  useEffect(() => {
    const unsubTurn = voiceController.onTurn((turn, transcript) => {
      if (transcript) {
        addMessage({ role: 'user', text: transcript });
      }
      applyTurn(turn, transcript);
    });
    return () => {
      unsubTurn();
    };
  }, [voiceController, applyTurn]);

  const handleUserSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = inputValue.trim();
    if (!trimmed) return;

    addMessage({ role: 'user', text: trimmed });
    setInputValue('');

    // Run the full conversation pipeline through the manager.
    const turn = manager.process(trimmed);
    applyTurn(turn, trimmed);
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

  const completePlanPreparation = () => {
    setPlanStep(3);
    setIsPlanReady(true);
    addMessage({ role: 'assistant', text: 'All information has been collected. Here is the complete hiring plan.' });
  };

  return (
    <div className="min-h-screen bg-slate-950/90 px-4 py-6 sm:px-6 lg:px-8">
      <div className="mx-auto flex max-w-[1400px] flex-col gap-6">
        <header className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
          <div className="flex flex-col gap-6 xl:flex-row xl:items-center xl:justify-between">
            <div>
              <p className="text-sm uppercase tracking-[0.24em] text-indigo-300/80">RecruitAI OS</p>
              <h1 className="mt-3 text-4xl font-semibold text-white md:text-5xl">Conversation Engine</h1>
              <p className="mt-3 max-w-2xl text-base leading-8 text-slate-300">
                An HR planner that detects hiring requests, collects missing details one at a time, and prepares a confirmation-ready hiring workflow.
              </p>
            </div>
            <div className="inline-flex items-center gap-3 rounded-3xl border border-white/10 bg-slate-950/70 px-5 py-4 text-sm text-slate-200 shadow-inner">
              <span className="inline-flex h-10 w-10 items-center justify-center rounded-2xl bg-indigo-500/15 text-indigo-300">Voice</span>
              Voice Enabled
            </div>
          </div>
        </header>

        {/* Voice Assistant Widget - Integrated into the header area */}
        <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-4 shadow-glow backdrop-blur-xl">
          <VoiceAssistantWidget controller={voiceController} />
        </div>

        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_420px]">
          <section className="space-y-6">
            <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
              <div className="space-y-4">
                {messages.map((message, index) => (
                  <ChatMessage key={`${index}-${message.text}`} message={message} />
                ))}
              </div>

              <form onSubmit={handleUserSubmit} className="mt-6 flex flex-col gap-4 sm:flex-row">
                <label className="sr-only" htmlFor="chat-input">
                  Send a message
                </label>
                <input
                  id="chat-input"
                  value={inputValue}
                  onChange={(event) => setInputValue(event.target.value)}
                  placeholder={activeRequest ? 'Answer the prompt or add context...' : 'Ask RecruitAI about hiring or recruiting...'}
                  className="min-h-[52px] flex-1 rounded-3xl border border-white/10 bg-slate-950/80 px-5 py-4 text-sm text-slate-100 outline-none transition focus:border-indigo-400 focus:ring-2 focus:ring-indigo-500/20"
                />
                <button
                  type="submit"
                  className="inline-flex h-14 items-center justify-center rounded-3xl bg-indigo-500 px-6 text-sm font-semibold text-white transition hover:bg-indigo-400"
                >
                  Send
                </button>
              </form>
            </div>
          </section>

          <aside className="space-y-6">
            <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
              <p className="text-sm uppercase tracking-[0.2em] text-indigo-300/80">Quick start</p>
              <h2 className="mt-2 text-2xl font-semibold text-white">Assistant prompt</h2>
              <p className="mt-4 text-sm leading-7 text-slate-400">
                Send a hiring request like “I need to hire a product manager for our Bangalore office” and the assistant will guide you through planning without calling backend APIs.
              </p>
            </div>

            <PlanTimeline currentStep={planStep} />

            {activeRequest && !isPlanReady && (
              <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
                <p className="text-sm uppercase tracking-[0.2em] text-indigo-300/80">Next question</p>
                <p className="mt-3 text-lg font-semibold text-white">
                  {manager.getState().memory.role
                    ? 'Continue adding details or confirm the plan.'
                    : 'What role are you hiring for?'}
                </p>
              </div>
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
    </div>
  );
}
