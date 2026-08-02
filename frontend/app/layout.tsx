import './globals.css';
import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'RecruitAI OS',
  description: 'Enterprise HR AI dashboard',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="h-full">
      <body className="min-h-screen bg-slate-950 text-slate-100 antialiased">{children}</body>
    </html>
  );
}
