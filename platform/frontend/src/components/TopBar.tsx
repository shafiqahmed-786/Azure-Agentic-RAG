"use client";

import { LogOut, Menu } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { Button } from "./ui/button";
import { ThemeToggle } from "./ThemeToggle";

export function TopBar({ onMenuClick, title }: { onMenuClick: () => void; title: string }) {
  const { logout, user } = useAuth();
  return (
    <header className="flex h-14 items-center justify-between gap-2 border-b bg-card px-4">
      <div className="flex items-center gap-2">
        <Button aria-label="Open menu" className="lg:hidden" onClick={onMenuClick} size="icon" variant="ghost">
          <Menu className="h-5 w-5" />
        </Button>
        <h1 className="text-base font-semibold">{title}</h1>
      </div>
      <div className="flex items-center gap-2">
        {user && (
          <span className="hidden text-sm text-muted-foreground sm:block" aria-label="Signed in as">
            {user.full_name || user.email}
          </span>
        )}
        <ThemeToggle />
        <Button aria-label="Sign out" onClick={() => void logout()} size="sm" variant="outline">
          <LogOut className="h-4 w-4" aria-hidden="true" />
          <span className="hidden sm:inline">Sign out</span>
        </Button>
      </div>
    </header>
  );
}
