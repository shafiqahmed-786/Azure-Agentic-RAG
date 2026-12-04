"use client";

import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";
import { Sidebar } from "@/components/Sidebar";
import { TopBar } from "@/components/TopBar";
import { ProtectedRoute } from "@/lib/auth";

const TITLES: Record<string, string> = {
  "/agents": "Agents",
  "/analytics": "Analytics",
  "/azure": "Azure Integrations",
  "/chat": "Chat",
  "/dashboard": "Dashboard",
  "/documents": "Documents",
  "/evaluation": "Evaluation",
  "/knowledge-bases": "Knowledge Bases",
  "/playground": "Retrieval Playground",
  "/profile": "Profile",
  "/settings": "Settings",
  "/workspaces": "Workspaces",
  "/admin": "Admin",
};

export default function AppLayout({ children }: { children: ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const pathname = usePathname();
  const title = TITLES[pathname] ?? "Agentic RAG Studio";

  return (
    <ProtectedRoute>
      <div className="flex min-h-screen">
        <Sidebar mobileOpen={mobileOpen} onClose={() => setMobileOpen(false)} />
        <div className="flex min-w-0 flex-1 flex-col">
          <TopBar onMenuClick={() => setMobileOpen(true)} title={title} />
          <main className="mx-auto w-full max-w-6xl flex-1 p-4 sm:p-6">{children}</main>
        </div>
      </div>
    </ProtectedRoute>
  );
}
