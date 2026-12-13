"use client";

import { useState, type ReactNode } from "react";
import { motion } from "framer-motion";
import AppSidebar from "./AppSidebar";
import AppTopbar from "./AppTopbar";
import { cn } from "@/lib/utils";

type AppShellProps = {
  children: ReactNode;
};

export default function AppShell({ children }: AppShellProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <div className="flex h-screen overflow-hidden">
      {/* Sidebar */}
      <div className={cn(
        "hidden shrink-0 border-r border-white/10 bg-slate-950/80 backdrop-blur-xl transition-all duration-300 md:block",
        collapsed ? "w-20" : "w-64"
      )}>
        <AppSidebar collapsed={collapsed} />
      </div>
      {mobileOpen && <button aria-label="Close navigation overlay" className="fixed inset-0 z-40 bg-black/60 md:hidden" onClick={() => setMobileOpen(false)} />}
      <div className={cn("fixed inset-y-0 left-0 z-50 border-r border-white/10 bg-slate-950 shadow-2xl transition-transform md:hidden", mobileOpen ? "translate-x-0" : "-translate-x-full")}>
        <AppSidebar collapsed={false} mobileOpen onClose={() => setMobileOpen(false)} />
      </div>

      {/* Main column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <AppTopbar onToggleSidebar={() => { if (window.matchMedia("(max-width: 767px)").matches) setMobileOpen((open) => !open); else setCollapsed((c) => !c); }} />
        <motion.main
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, ease: "easeOut" }}
          className="flex-1 overflow-y-auto"
        >
          {children}
        </motion.main>
      </div>
    </div>
  );
}
