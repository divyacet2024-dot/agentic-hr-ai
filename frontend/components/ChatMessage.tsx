type Message = {
  role: 'assistant' | 'user' | 'system';
  text: string;
};

export default function ChatMessage({ message }: { message: Message }) {
  const isAssistant = message.role === 'assistant';

  return (
    <div className={`rounded-3xl border p-4 ${
      isAssistant
        ? 'border-indigo-500/20 bg-indigo-500/10 text-slate-100'
        : 'border-white/10 bg-slate-950/70 text-slate-200'
    }`}>
      <p className="text-xs uppercase tracking-[0.2em] text-slate-400">{message.role === 'assistant' ? 'RecruitAI' : 'You'}</p>
      <p className="mt-3 whitespace-pre-wrap text-sm leading-7">{message.text}</p>
    </div>
  );
}
