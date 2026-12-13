"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Search, Bell, PanelLeft, UserRound, Settings, LogOut, ChevronDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/AuthContext";

type AppTopbarProps = {
  onToggleSidebar: () => void;
};

export default function AppTopbar({ onToggleSidebar }: AppTopbarProps) {
  const { user, logout } = useAuth();
  const router = useRouter();
  const [profileOpen, setProfileOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const initials = (user?.name || user?.email || "U").split(/[\s@]/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join("");

  return (
    <header className="glass-strong sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-white/10 px-4 sm:px-6">
      <Button variant="ghost" size="icon" onClick={onToggleSidebar} aria-label="Toggle sidebar" className="text-slate-300">
        <PanelLeft className="h-5 w-5" />
      </Button>
      <div className="relative hidden max-w-md flex-1 sm:block">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
        <Input placeholder="Search candidates, roles, documents..." className="h-10 rounded-xl border-white/10 bg-slate-950/50 pl-9" aria-label="Search workspace" />
      </div>
      <div className="ml-auto flex items-center gap-2">
        <div className="relative">
          <Button variant="ghost" size="icon" aria-label="Notifications" aria-expanded={notificationsOpen} onClick={() => { setNotificationsOpen((open) => !open); setProfileOpen(false); }} className="relative text-slate-300">
            <Bell className="h-5 w-5" />
          </Button>
          {notificationsOpen && <div role="status" className="absolute right-0 top-12 z-50 w-72 rounded-2xl border border-white/10 bg-slate-900 p-4 text-sm shadow-xl"><p className="font-semibold text-white">Notifications</p><p className="mt-2 text-slate-400">Live pipeline updates are available in your dashboard activity feed.</p><Link href="/dashboard" onClick={() => setNotificationsOpen(false)} className="mt-3 inline-block text-indigo-300 hover:text-white">Open command center</Link></div>}
        </div>
        <div className="relative">
          <button type="button" aria-label="Open profile menu" aria-expanded={profileOpen} onClick={() => { setProfileOpen((open) => !open); setNotificationsOpen(false); }} className="flex items-center gap-2 rounded-xl p-1.5 text-slate-200 hover:bg-white/5">
            <span className="grid h-9 w-9 place-items-center rounded-full bg-gradient-to-br from-primary to-secondary text-xs font-bold text-white">{initials || <UserRound className="h-4 w-4" />}</span>
            <span className="hidden max-w-36 text-left sm:block"><span className="block truncate text-xs font-semibold">{user?.name || "Team member"}</span><span className="block text-[10px] capitalize text-slate-400">{user?.role?.replace(/_/g, " ") || "Signed in"}</span></span>
            <ChevronDown className="hidden h-4 w-4 sm:block" />
          </button>
          {profileOpen && <div role="menu" className="absolute right-0 top-12 z-50 w-56 rounded-2xl border border-white/10 bg-slate-900 p-2 shadow-xl">
            <div className="border-b border-white/10 px-3 py-2"><p className="truncate text-sm font-medium text-white">{user?.name || "Team member"}</p><p className="truncate text-xs text-slate-400">{user?.email || ""}</p></div>
            <Link role="menuitem" href="/profile" onClick={() => setProfileOpen(false)} className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm text-slate-300 hover:bg-white/5"><UserRound className="h-4 w-4" /> Profile</Link>
            <Link role="menuitem" href="/settings" onClick={() => setProfileOpen(false)} className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm text-slate-300 hover:bg-white/5"><Settings className="h-4 w-4" /> Settings</Link>
            <button role="menuitem" type="button" onClick={() => { setProfileOpen(false); void logout().then(() => router.push("/login")); }} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-rose-300 hover:bg-rose-500/10"><LogOut className="h-4 w-4" /> Log out</button>
          </div>}
        </div>
      </div>
    </header>
  );
}
