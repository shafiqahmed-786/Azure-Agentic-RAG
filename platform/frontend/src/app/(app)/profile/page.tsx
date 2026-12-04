"use client";

import { useAuth } from "@/lib/auth";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDate } from "@/lib/utils";

export default function ProfilePage() {
  const { user, isLoading } = useAuth();

  if (isLoading) return <LoadingSkeleton rows={2} />;
  if (!user) {
    return (
      <Card>
        <CardContent className="py-8">
          <p className="text-sm text-muted-foreground">No profile information available.</p>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Profile</CardTitle>
      </CardHeader>
      <CardContent>
        <dl className="grid gap-3 text-sm sm:grid-cols-2">
          <div>
            <dt className="text-muted-foreground">Full name</dt>
            <dd className="font-medium">{user.full_name}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Email</dt>
            <dd className="font-medium">{user.email}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Role</dt>
            <dd>
              {user.role ? <Badge>{user.role}</Badge> : <span className="text-muted-foreground">—</span>}
              {user.is_admin && <Badge className="ml-2">Admin</Badge>}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Member since</dt>
            <dd>{formatDate(user.created_at)}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">User ID</dt>
            <dd className="break-all font-mono text-xs">{user.id}</dd>
          </div>
        </dl>
        <p className="mt-4 text-xs text-muted-foreground">
          Profile editing is not part of the current API contract — name and email changes are handled by an
          administrator.
        </p>
      </CardContent>
    </Card>
  );
}
