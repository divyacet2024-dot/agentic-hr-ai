"use client";


import { useState, useEffect, useRef, useCallback } from "react";
import { useRouter } from "next/navigation";
import { motion } from "framer-motion";
import {
  Send,
  Sparkles,
  FileText,
  TrendingUp,
  Database,
  Mail,
  Calendar,
  Cable,
  Users,
  BarChart3,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  X,
} from "lucide-react";

import { useAuth } from "@/contexts/AuthContext";
import {
  aiAssistant,
  AIAssistant,
  AssistantTurn,
} from "@/conversation/AIAssistant";
import { workflowManager, WorkflowState } from "@/conversation/WorkflowManager";
import { agenticOrchestrator, agentMemory } from "@/conversation/AgenticOrchestrator";
import { voiceManager } from "@/voice/VoiceManager";
import { VoiceConversationController } from "@/voice/VoiceConversationController";

import AnimatedVoiceOrb, {
  VoiceOrbMini,
} from "@/components/common/AnimatedVoiceOrb";
import AIThinking from "@/components/common/AIThinking";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import GlassCard from "@/components/common/GlassCard";
import { cn } from "@/lib/utils";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const NAME_INTRODUCTION = /^(?:my name is|call me|i am|i'm)\s+([a-z][a-z'-]{0,39})(?:\s|[,.!?]|$)/i;
const NON_NAME_INTRODUCTIONS = new Set([
  "a",
  "an",
  "available",
  "fine",
  "happy",
  "here",
  "interested",
  "looking",
  "new",
  "not",
  "ready",
  "trying",
  "working",
]);

type ThinkingStage =
  | "idle"
  | "understanding"
  | "planning"
  | "selecting"
  | "executing"
  | "generating"
  | "completed";

type VoiceStatus =
  | "idle"
  | "listening"
  | "processing"
  | "speaking"
  | "error";

interface ToolExecution {
  name: string;
  status: "idle" | "running" | "completed" | "error";
  icon: any;
}

interface QuickAction {
  label: string;
  icon: any;
  action: () => void;
}

export default function AIExecutiveHome() {
  const router = useRouter();
  const { user, isAuthenticated, isLoading: authLoading } = useAuth();

  // Keep the existing AI Assistant instance
  const aiAssistantRef = useRef<AIAssistant | null>(null);

  if (!aiAssistantRef.current) {
    aiAssistantRef.current = aiAssistant;
  }

  const assistant = aiAssistantRef.current;

  // Keep the existing Voice Controller
  const voiceControllerRef =
    useRef<VoiceConversationController | null>(null);

  if (!voiceControllerRef.current) {
    voiceControllerRef.current =
      new VoiceConversationController(assistant, voiceManager);
  }

  const voiceController = voiceControllerRef.current;

  // State
  const [messages, setMessages] = useState<
    Array<{ role: "user" | "assistant"; text: string }>
  >([]);

  const [inputValue, setInputValue] = useState("");

  const [thinkingStage, setThinkingStage] =
    useState<ThinkingStage>("idle");

  const [workflowState, setWorkflowState] =
    useState<WorkflowState>(workflowManager.getState());

  const [voiceState, setVoiceState] = useState<{
    status: VoiceStatus;
    transcript: string;
  }>({
    status: "idle",
    transcript: "",
  });
  const [voiceError, setVoiceError] = useState<string | null>(null);

  const [isTyping, setIsTyping] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const scrollRef = useRef<HTMLDivElement>(null);
  const hasWelcomedUserRef = useRef(false);

  // Real candidate results from agentic orchestrator
  const [candidates, setCandidates] = useState<any[]>([]);
  const [showCandidates, setShowCandidates] = useState(false);

  // Tool executions
  const [toolExecutions, setToolExecutions] =
    useState<ToolExecution[]>([
      {
        name: "Resume Parser",
        status: "idle",
        icon: FileText,
      },
      {
        name: "Semantic Ranking",
        status: "idle",
        icon: TrendingUp,
      },
      {
        name: "RAG Engine",
        status: "idle",
        icon: Database,
      },
      {
        name: "Email Service",
        status: "idle",
        icon: Mail,
      },
      {
        name: "Calendar",
        status: "idle",
        icon: Calendar,
      },
      {
        name: "MCP Connectors",
        status: "idle",
        icon: Cable,
      },
    ]);

  // AI Memory
  const [aiMemory] = useState({
    currentTask: "Awaiting your instructions",
    previousTask: "System initialized",
    pendingApprovals: 0,
  });

  // Subscribe to workflow updates
  useEffect(() => {
    const unsubscribe = workflowManager.subscribe(setWorkflowState);

    return unsubscribe;
  }, []);

  // Auto-scroll conversation
  useEffect(() => {
    scrollRef.current?.scrollIntoView({
      behavior: "smooth",
    });
  }, [messages]);

  // Redirect to login if not authenticated
  useEffect(() => {
    if (!isAuthenticated && !authLoading) {
      router.replace("/login");
    }
  }, [isAuthenticated, authLoading, router]);

  // Wire authenticated user's identity into AI and voice
  useEffect(() => {
    const displayName = user?.name?.trim();
    assistant.setUserId(user?.user_id ?? null);

    if (displayName) {
      // AuthContext receives this value from the authenticated /api/auth/me
      // profile. Preserve it rather than deriving a potentially incorrect
      // first-name fragment for voice and chat personalization.
      assistant.setUserName(displayName);
      voiceController.setUserName(displayName);

      if (!hasWelcomedUserRef.current) {
        setMessages([
          {
            role: "assistant",
            text: assistant.setGreeting(displayName),
          },
        ]);
        hasWelcomedUserRef.current = true;
      }
    }
  }, [user, assistant, voiceController]);

  // Voice is deliberately opt-in. Automatically opening SpeechRecognition on
  // login triggers browser permission errors and is especially noisy in React
  // development mode, where effects are mounted twice.

  // Voice state handler
  useEffect(() => {
    const unsubscribeState = voiceController.onStateChange((state) => {
      setVoiceState((prev) => ({
        ...prev,
        status: state,
      }));
    });
    const unsubscribeError = voiceController.onError(setVoiceError);

    return () => {
      unsubscribeState();
      unsubscribeError();
    };
  }, [voiceController]);

  // Handle AI turn
  const handleTurn = useCallback(
    (turn: AssistantTurn) => {
      if (turn.isWorkflow) {
        const searchResults = agentMemory.getSearchResults();
        if (searchResults && searchResults.candidates.length > 0) {
          setCandidates(searchResults.candidates);
          setShowCandidates(true);
        }
      }

      setMessages((prev) => [...prev, { role: "assistant", text: turn.text }]);
      setThinkingStage("completed");
    },
    []
  );

  // Voice turn handler
  useEffect(() => {
    const unsubscribe = voiceController.onTurn(
      (turn, transcript) => {
        console.log(
          "[AIExecutiveHome] Voice turn received:",
          turn
        );

        if (transcript) {
          setMessages((prev) => [
            ...prev,
            {
              role: "user",
              text: transcript,
            },
          ]);
        }

        handleTurn(turn);
      }
    );

    return () => unsubscribe();
  }, [voiceController, handleTurn]);

  // Text input handler
  const handleUserSubmit = async (
    e: React.FormEvent
  ) => {
    e.preventDefault();

    const trimmed = inputValue.trim();

    if (!trimmed || isSubmitting) {
      return;
    }

    setMessages((prev) => [
      ...prev,
      {
        role: "user",
        text: trimmed,
      },
    ]);

    setInputValue("");
    setIsSubmitting(true);
    setIsTyping(true);
    setThinkingStage("understanding");

    const introducedName = trimmed.match(NAME_INTRODUCTION)?.[1];
    if (introducedName && !NON_NAME_INTRODUCTIONS.has(introducedName.toLowerCase())) {
      assistant.setUserName(introducedName);
      voiceController.setUserName(introducedName);
    }

    try {
      const turn = await assistant.process(trimmed);
      handleTurn(turn);
    } catch (error) {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: error instanceof Error
            ? `I couldn't complete that request: ${error.message}`
            : "I couldn't complete that request. Please try again.",
        },
      ]);
      setThinkingStage("idle");
    } finally {
      setIsTyping(false);
      setIsSubmitting(false);
    }
  };

  // Quick actions
  const quickActions: QuickAction[] = [
    {
      label: "Hire Candidate",
      icon: Users,
      action: () => router.push("/jobs?new=1"),
    },
    {
      label: "Analyze Resume",
      icon: FileText,
      action: () => router.push("/talent-pool?upload=1"),
    },
    {
      label: "Search Knowledge",
      icon: Database,
      action: () => router.push("/knowledge"),
    },
    {
      label: "View Analytics",
      icon: BarChart3,
      action: () => router.push("/analytics"),
    },
    {
      label: "Open Connectors",
      icon: Cable,
      action: () => router.push("/integrations"),
    },
  ];

  // Loading state
  if (authLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950">
        <div className="text-center">
          <div className="mx-auto mb-4 h-8 w-8 animate-spin rounded-full border-2 border-indigo-500 border-t-transparent" />

          <p className="text-slate-400">
            Loading...
          </p>
        </div>
      </div>
    );
  }

  // Navigation to login is handled above
  if (!isAuthenticated) {
    return null;
  }

  return (
    <div className="min-h-screen bg-slate-950">
      {/* Header */}
      <div className="border-b border-white/10 bg-slate-950/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <div>
            <h1 className="text-2xl font-bold text-white">
              RecruitAI Executive
            </h1>

            <p className="text-sm text-slate-400">
              Autonomous Recruitment Intelligence
            </p>
          </div>

          <div className="flex items-center gap-4">
            <div className="flex items-center gap-2 rounded-full border border-white/10 bg-slate-900/50 px-4 py-2">
              <VoiceOrbMini
                active={voiceState.status !== "idle"}
              />

              <span className="text-sm text-slate-300">
                {voiceState.status === "idle"
                  ? "Voice Ready"
                  : voiceState.status === "listening"
                  ? "Listening..."
                  : voiceState.status === "processing"
                  ? "Thinking..."
                  : voiceState.status === "speaking"
                  ? "Speaking — tap to interrupt"
                  : voiceState.status === "error"
                  ? "Voice unavailable"
                  : "Voice unavailable"}
              </span>
            </div>

            <div className="flex items-center gap-3">
              <div className="text-right">
                <p className="text-sm font-medium text-white">
                  {user?.name || "User"}
                </p>

                <p className="text-xs capitalize text-slate-400">
                  {user?.role?.replace("_", " ") ||
                    "HR Manager"}
                </p>
              </div>

              <div className="h-10 w-10 rounded-full bg-gradient-to-br from-indigo-500 to-purple-600" />
            </div>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div className="mx-auto max-w-7xl px-6 py-8">
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Left Panel */}
          <div className="space-y-4 lg:col-span-3">
            {/* AI Thinking Panel */}
            <GlassCard className="p-4">
              <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
                AI Thinking
              </h3>

              <div className="space-y-2">
                {[
                  {
                    stage: "understanding",
                    label: "Understanding",
                  },
                  {
                    stage: "planning",
                    label: "Planning",
                  },
                  {
                    stage: "selecting",
                    label: "Selecting Tools",
                  },
                  {
                    stage: "executing",
                    label: "Executing",
                  },
                  {
                    stage: "generating",
                    label: "Generating",
                  },
                ].map((item) => (
                  <div
                    key={item.stage}
                    className={cn(
                      "flex items-center gap-2 rounded-lg px-3 py-2 text-sm transition-all",

                      thinkingStage === item.stage
                        ? "bg-indigo-500/20 text-indigo-300"
                        : thinkingStage === "completed"
                        ? "bg-emerald-500/10 text-emerald-400"
                        : "text-slate-500"
                    )}
                  >
                    {thinkingStage === item.stage && (
                      <motion.div
                        className="h-2 w-2 rounded-full bg-indigo-400"
                        animate={{
                          scale: [1, 1.5, 1],
                        }}
                        transition={{
                          duration: 1,
                          repeat: Infinity,
                        }}
                      />
                    )}

                    {thinkingStage !== item.stage &&
                      thinkingStage !== "completed" && (
                        <div className="h-2 w-2 rounded-full bg-slate-600" />
                      )}

                    {thinkingStage === "completed" && (
                      <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                    )}

                    <span>{item.label}</span>
                  </div>
                ))}
              </div>
            </GlassCard>

            {/* Tool Execution Panel */}
            <GlassCard className="p-4">
              <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
                Live Tools
              </h3>

              <div className="space-y-2">
                {toolExecutions.map((tool) => (
                  <div
                    key={tool.name}
                    className="flex items-center justify-between rounded-lg px-3 py-2"
                  >
                    <div className="flex items-center gap-2">
                      <tool.icon
                        className={cn(
                          "h-4 w-4",

                          tool.status === "running" &&
                            "animate-pulse text-indigo-400",

                          tool.status === "completed" &&
                            "text-emerald-400",

                          tool.status === "error" &&
                            "text-red-400",

                          tool.status === "idle" &&
                            "text-slate-500"
                        )}
                      />

                      <span className="text-sm text-slate-300">
                        {tool.name}
                      </span>
                    </div>

                    {tool.status === "running" && (
                      <RefreshCw className="h-4 w-4 animate-spin text-indigo-400" />
                    )}

                    {tool.status === "completed" && (
                      <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                    )}
                  </div>
                ))}
              </div>
            </GlassCard>

            {/* AI Memory Panel */}
            <GlassCard className="p-4">
              <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
                AI Memory
              </h3>

              <div className="space-y-3">
                <div>
                  <p className="text-[10px] uppercase tracking-wider text-slate-500">
                    Current Task
                  </p>

                  <p className="text-sm text-slate-300">
                    {aiMemory.currentTask}
                  </p>
                </div>

                <div>
                  <p className="text-[10px] uppercase tracking-wider text-slate-500">
                    Previous Task
                  </p>

                  <p className="text-sm text-slate-300">
                    {aiMemory.previousTask}
                  </p>
                </div>

                <div>
                  <p className="text-[10px] uppercase tracking-wider text-slate-500">
                    Pending Approvals
                  </p>

                  <div className="flex items-center gap-2">
                    <span className="text-sm text-slate-300">
                      {aiMemory.pendingApprovals}
                    </span>

                    {aiMemory.pendingApprovals > 0 && (
                      <AlertCircle className="h-4 w-4 text-amber-400" />
                    )}
                  </div>
                </div>
              </div>
            </GlassCard>
          </div>

          {/* Center Panel */}
          <div className="space-y-6 lg:col-span-6">
            {/* AI Orb */}
            <div className="flex justify-center py-8">
              {voiceError && (
                <p role="alert" className="mb-3 max-w-md text-center text-sm text-red-400">
                  {voiceError}
                </p>
              )}
              <AnimatedVoiceOrb
                state={voiceState}
                onToggle={() => {
                  if (voiceState.status === "idle") {
                    voiceController.activate();
                  } else if (voiceState.status === "speaking" || voiceState.status === "processing") {
                    voiceController.interruptAndListen();
                  } else {
                    voiceController.stopListening();

                    setVoiceState({
                      status: "idle",
                      transcript: "",
                    });
                  }
                }}
                size="lg"
              />
            </div>

            {/* Conversation */}
            <GlassCard className="flex min-h-[400px] flex-col p-6">
              <div className="flex-1 space-y-4 overflow-y-auto">
                {messages.map((message, index) => (
                  <div
                    key={index}
                    className={cn(
                      "flex gap-3",
                      message.role === "user" &&
                        "flex-row-reverse"
                    )}
                  >
                    <div
                      className={cn(
                        "flex h-8 w-8 shrink-0 items-center justify-center rounded-full",

                        message.role === "user"
                          ? "bg-gradient-to-br from-indigo-500 to-purple-600"
                          : "bg-gradient-to-br from-emerald-500 to-teal-600"
                      )}
                    >
                      {message.role === "user" ? (
                        <span className="text-xs font-bold text-white">
                          HR
                        </span>
                      ) : (
                        <Sparkles className="h-4 w-4 text-white" />
                      )}
                    </div>

                    <div
                      className={cn(
                        "max-w-[80%] rounded-2xl px-4 py-3 text-sm",

                        message.role === "user"
                          ? "bg-indigo-500/20 text-white"
                          : "bg-slate-800/50 text-slate-200"
                      )}
                    >
                      {message.text}
                    </div>
                  </div>
                ))}

                {isTyping && (
                  <AIThinking
                    message="AI is responding..."
                    size="sm"
                  />
                )}

                <div ref={scrollRef} />
              </div>

              {/* Candidate Results */}
              {showCandidates && candidates.length > 0 && (
                <div className="mt-4 border-t border-white/10 pt-4">
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="text-sm font-semibold text-white">
                      Top Candidates ({candidates.length})
                    </h3>
                    <button
                      onClick={() => setShowCandidates(false)}
                      className="text-slate-400 hover:text-white"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>
                  <div className="space-y-2 max-h-[300px] overflow-y-auto">
                    {candidates.slice(0, 10).map((candidate, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between rounded-lg border border-white/10 bg-slate-900/50 p-3"
                      >
                        <div className="flex items-center gap-3">
                          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-indigo-500/20 text-xs font-bold text-indigo-300">
                            {idx + 1}
                          </div>
                          <div>
                            <p className="text-sm font-medium text-white">
                              {candidate.candidate_name || candidate.name || "Unknown"}
                            </p>
                            <p className="text-xs text-slate-400">
                              {candidate.experience || "Experience not specified"}
                              {candidate.location ? ` · ${candidate.location}` : ""}
                            </p>
                          </div>
                        </div>
                        <div className="text-right">
                          <p className="text-sm font-semibold text-emerald-400">
                            {candidate.score ?? candidate.final_match_score ?? "N/A"}%
                          </p>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Input */}
              <form
                onSubmit={handleUserSubmit}
                className="mt-4 flex gap-3"
              >
                <Input
                  value={inputValue}
                  onChange={(e) =>
                    setInputValue(e.target.value)
                  }
                  placeholder="Ask RecruitAI anything..."
                  className="flex-1 rounded-xl border-white/10 bg-slate-800/50 px-4"
                />

                <Button
                  type="submit"
                  size="icon"
                  className="rounded-xl"
                  disabled={isSubmitting}
                  aria-label={isSubmitting ? "RecruitAI is responding" : "Send message"}
                >
                  {isSubmitting
                    ? <RefreshCw className="h-4 w-4 animate-spin" />
                    : <Send className="h-4 w-4" />}
                </Button>
              </form>
            </GlassCard>

            {/* Quick Actions */}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-5">
              {quickActions.map((action) => (
                <motion.button
                  key={action.label}
                  whileHover={{ scale: 1.05 }}
                  whileTap={{ scale: 0.95 }}
                  onClick={action.action}
                  className="flex flex-col items-center gap-2 rounded-2xl border border-white/10 bg-slate-900/40 p-4 transition-colors hover:border-indigo-500/30 hover:bg-indigo-500/10"
                >
                  <action.icon className="h-5 w-5 text-indigo-400" />

                  <span className="text-xs text-slate-300">
                    {action.label}
                  </span>
                </motion.button>
              ))}
            </div>
          </div>

          {/* Right Panel */}
          <div className="space-y-4 lg:col-span-3">
            {/* Active Workflows */}
            <GlassCard className="p-4">
              <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
                Active Workflows
              </h3>

              <div className="space-y-3">
                {workflowState.phase === "idle" ? (
                  <p className="text-sm text-slate-500">
                    No active workflows
                  </p>
                ) : (
                  workflowState.steps.map((step) => (
                    <div
                      key={step.index}
                      className="flex items-center gap-2"
                    >
                      {step.status === "done" ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                      ) : step.status === "running" ? (
                        <motion.div
                          className="h-4 w-4 rounded-full border-2 border-indigo-400 border-t-transparent"
                          animate={{
                            rotate: 360,
                          }}
                          transition={{
                            duration: 1,
                            repeat: Infinity,
                            ease: "linear",
                          }}
                        />
                      ) : (
                        <div className="h-4 w-4 rounded-full border-2 border-slate-600" />
                      )}

                      <span
                        className={cn(
                          "text-sm",

                          step.status === "done" &&
                            "text-emerald-300",

                          step.status === "running" &&
                            "text-indigo-300",

                          step.status !== "done" &&
                            step.status !== "running" &&
                            "text-slate-500"
                        )}
                      >
                        {step.label}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </GlassCard>

            {/* Stats */}
            <GlassCard className="p-4">
              <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
                Today
              </h3>

              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm text-slate-400">
                    Candidates Processed
                  </span>

                  <span className="text-sm font-semibold text-white">
                    0
                  </span>
                </div>

                <div className="flex items-center justify-between">
                  <span className="text-sm text-slate-400">
                    Resumes Analyzed
                  </span>

                  <span className="text-sm font-semibold text-white">
                    0
                  </span>
                </div>

                <div className="flex items-center justify-between">
                  <span className="text-sm text-slate-400">
                    Interviews Scheduled
                  </span>

                  <span className="text-sm font-semibold text-white">
                    0
                  </span>
                </div>
              </div>
            </GlassCard>
          </div>
        </div>
      </div>
    </div>
  );
}
