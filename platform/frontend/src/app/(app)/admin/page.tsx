"use client";

import { useQuery } from "@tanstack/react-query";
import { ShieldAlert } from "lucide-react";
import { DataTable } from "@/components/DataTable";
import { EmptyState } from "@/components/EmptyState";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { Badge } from "@/components/ui/badge";
import { useAuth } from "@/lib/auth";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/utils";
import type { User } from "@/lib/types";

export default function AdminPage() {
  const { user } = useAuth();
  const isAdmin = user?.is_admin === true || user?.role === "admin";

  const users = useQuery({
    enabled: isAdmin,
    queryFn: () => api<User[]>("/api/v1/users"),
    queryKey: ["users"],
  });

  if (!isAdmin) {
    return (
      <EmptyState
        title="Admin access required"
        description="This page is only available to administrators. If you need access, ask a workspace administrator to grant you the admin role."
      />
    );
  }

  if (users.isLoading) return <LoadingSkeleton rows={4} />;

  if (users.isError) {
    return (
      <EmptyState
        title="Could not load users"
        description={users.error instanceof Error ? users.error.message : "The user list endpoint did not respond."}
      />
    );
  }

  return (
    <div className="space-y-4">
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <ShieldAlert className="h-4 w-4" aria-hidden="true" />
        Admin area — user list is read-only in this release.
      </p>
      {users.data && users.data.length > 0 ? (
        <DataTable
          columns={[
            { key: "name", label: "Name" },
            { key: "email", label: "Email" },
            { key: "role", label: "Role" },
            { key: "created", label: "Created" },
          ]}
          rows={users.data.map((u) => ({
            created: formatDate(u.created_at),
            email: u.email,
            name: <span className="font-medium">{u.full_name}</span>,
            role: u.is_admin || u.role === "admin" ? <Badge>Admin</Badge> : <Badge variant="secondary">{u.role ?? "user"}</Badge>,
          }))}
        />
      ) : (
        <EmptyState title="No users found" description="The backend returned an empty user list." />
      )}
    </div>
  );
}
