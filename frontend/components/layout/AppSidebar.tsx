"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion } from "framer-motion";
import {
  LayoutDashboard, BriefcaseBusiness, Users, UserCheck, CalendarDays, Clock3,
  ClipboardCheck, BarChart3, Database, Cable, Settings, Sparkles, UserRound,
  X,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useAuth } from "@/contexts/AuthContext";

const NAV_ITEMS = [
  { label: "Command center", href: "/dashboard", icon: LayoutDashboard },
  { label: "Jobs", href: "/jobs", icon: BriefcaseBusiness },
  { label: "Talent pool", href: "/talent-pool", icon: Users },
  { label: "Shortlisted", href: "/shortlisted", icon: UserCheck },
  { label: "Interviews", href: "/interviews", icon: CalendarDays },
  { label: "Waiting list", href: "/waiting-list", icon: Clock3 },
  { label: "Approvals", href: "/approvals", icon: ClipboardCheck },
  { label: "Meetings", href: "/meetings", icon: CalendarDays, manager: true },
  { label: "Analytics", href: "/analytics", icon: BarChart3 },
  { label: "Knowledge", href: "/knowledge", icon: Database },
  { label: "Integrations", href: "/integrations", icon: Cable },
];

type AppSidebarProps = {
  collapsed: boolean;
  mobileOpen?: boolean;
  onClose?: () => void;
};

export default function AppSidebar({ collapsed, mobileOpen = false, onClose }: AppSidebarProps) {
  const pathname = usePathname();
  const { user } = useAuth();
  const displayName = user?.name || 'Team member';
  const isManager = user?.role === 'recruiter' || user?.role === 'hr_manager';

  return (
    <aside
      className={cn(
        "flex h-full flex-col transition-all duration-300",
        collapsed ? "w-20" : "w-64",
        mobileOpen && "w-[min(20rem,85vw)]"
      )}
    >
      {/* Brand */}
      <div className={cn("flex items-center gap-3 px-4 py-5", collapsed && "justify-center px-2")}>
        <div className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-gradient-to-br from-primary to-secondary shadow-glow">
          <Sparkles className="h-5 w-5 text-white" />
        </div>
        {!collapsed && (
          <div className="flex min-w-0 flex-1 items-center justify-between leading-tight">
            <div><p className="text-base font-semibold text-white">RecruitAI</p>
              <p className="text-[11px] uppercase tracking-[0.2em] text-slate-400">Hiring workspace</p></div>
            {onClose && <button type="button" onClick={onClose} className="rounded-lg p-2 text-slate-400 hover:bg-white/10 md:hidden" aria-label="Close navigation"><X className="h-5 w-5" /></button>}
          </div>
        )}
      </div>

      {/* Nav */}
      <nav className="flex-1 space-y-1 px-3 py-2">
        {NAV_ITEMS.filter((item) => !item.manager || isManager).map((item) => {
          const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              className={cn(
                "group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors",
                active ? "text-white" : "text-slate-400 hover:bg-white/5 hover:text-white",
                collapsed && "justify-center px-0"
              )}
              title={item.label}
            >
              {active && (
                <motion.span
                  layoutId="sidebar-active"
                  className="absolute inset-0 rounded-xl bg-gradient-to-r from-primary/25 to-secondary/25 border border-primary/30"
                  transition={{ type: "spring", stiffness: 380, damping: 30 }}
                />
              )}
              <Icon className="relative z-10 h-5 w-5 shrink-0" />
              {!collapsed && <span className="relative z-10">{item.label}</span>}
            </Link>
          );
        })}
      </nav>

      {/* Footer */}
      <div className="space-y-1 border-t border-white/10 px-3 py-3">
        {!collapsed && (
          <Link
            href="/settings"
            className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium text-slate-400 transition-colors hover:bg-white/5 hover:text-white"
          >
            <Settings className="h-5 w-5 shrink-0" />
            Settings
          </Link>
        )}
        <Link
          href="/profile"
          className={cn(
            "flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium text-slate-400 transition-colors hover:bg-white/5 hover:text-white",
            collapsed && "justify-center px-0"
          )}
        >
          <div className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-primary/20 text-primary-300">
            <UserRound className="h-3 w-3" />
          </div>
          {!collapsed && <span>{displayName}</span>}
        </Link>
      </div>
    </aside>
  );
}
