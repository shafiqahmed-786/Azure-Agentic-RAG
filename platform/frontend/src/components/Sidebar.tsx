"use client";

import {
  BarChart3,
  Bot,
  Cloud,
  Database,
  FileText,
  FlaskConical,
  LayoutDashboard,
  MessagesSquare,
  Settings,
  Shield,
  SlidersHorizontal,
  User,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { Button } from "./ui/button";

const NAV = [
  { href: "/dashboard", icon: LayoutDashboard, label: "Dashboard" },
  { href: "/workspaces", icon: Database, label: "Workspaces" },
  { href: "/knowledge-bases", icon: Database, label: "Knowledge Bases" },
  { href: "/documents", icon: FileText, label: "Documents" },
  { href: "/chat", icon: MessagesSquare, label: "Chat" },
  { href: "/agents", icon: Bot, label: "Agents" },
  { href: "/playground", icon: SlidersHorizontal, label: "Retrieval Playground" },
  { href: "/evaluation", icon: FlaskConical, label: "Evaluation" },
  { href: "/analytics", icon: BarChart3, label: "Analytics" },
  { href: "/settings", icon: Settings, label: "Settings" },
  { href: "/azure", icon: Cloud, label: "Azure Integrations" },
  { href: "/profile", icon: User, label: "Profile" },
  { href: "/admin", icon: Shield, label: "Admin" },
];

export function Sidebar({ mobileOpen, onClose }: { mobileOpen: boolean; onClose: () => void }) {
  const pathname = usePathname();
  return (
    <>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 bg-black/50 lg:hidden" aria-hidden="true" onClick={onClose} />
      )}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-50 flex w-64 flex-col border-r bg-card transition-transform lg:static lg:translate-x-0",
          mobileOpen ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="flex h-14 items-center justify-between border-b px-4">
          <Link href="/dashboard" className="text-sm font-bold tracking-tight" onClick={onClose}>
            Agentic RAG Studio
          </Link>
          <Button aria-label="Close menu" className="lg:hidden" onClick={onClose} size="icon" variant="ghost">
            <X className="h-4 w-4" />
          </Button>
        </div>
        <nav className="flex-1 space-y-1 overflow-y-auto p-3" aria-label="Main navigation">
          {NAV.map((item) => {
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={onClose}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                  active ? "bg-accent text-accent-foreground" : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
                )}
              >
                <item.icon className="h-4 w-4" aria-hidden="true" />
                {item.label}
              </Link>
            );
          })}
        </nav>
        <div className="border-t p-3 text-xs text-muted-foreground">Enterprise Edition · v0.1.0</div>
      </aside>
    </>
  );
}
