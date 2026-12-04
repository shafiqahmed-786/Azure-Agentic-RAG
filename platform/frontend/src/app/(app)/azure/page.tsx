"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Cloud, HelpCircle, RefreshCw, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { EmptyState } from "@/components/EmptyState";
import { LoadingSkeleton } from "@/components/LoadingSkeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ApiRequestError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { AzureHealthResponse, AzureServiceHealth, AzureServiceKey, ProviderSettingsResponse } from "@/lib/types";
import { formatDate } from "@/lib/utils";

/**
 * Azure Integrations page (V2).
 *
 * All Azure status comes from the backend endpoint GET /api/v1/providers/azure-health
 * (verified present in `platform/backend/app/routers/providers.py`: returns
 * `{deployment_profile, services: {...}}` with backend keys `ai_search`, `ml`, `blob`,
 * `cosmos`, `monitor`, `content_safety`, `speech` — mapped to display keys here).
 * If that endpoint is ever absent (404) or unreachable, every service is shown as
 * "Unknown — backend health endpoint unavailable" and the page never crashes.
 * No secrets are handled here: the settings form only edits non-secret
 * metadata (deployment names / active provider) via PUT /api/v1/providers/settings,
 * and nothing is written to localStorage by this page.
 */

interface ServiceMeta {
  key: AzureServiceKey;
  label: string;
  description: string;
  configVars: string[];
  docs: string;
}

const SERVICES: ServiceMeta[] = [
  {
    configVars: ["AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_CHAT_DEPLOYMENT", "AZURE_OPENAI_EMBEDDING_DEPLOYMENT"],
    description: "Chat completions and embeddings for the agent supervisor and RAG pipeline.",
    docs: "docs/AZURE_OPENAI.md",
    key: "azure_openai",
    label: "Azure OpenAI",
  },
  {
    configVars: ["AZURE_SEARCH_ENDPOINT", "AZURE_SEARCH_KEY", "AZURE_SEARCH_INDEX"],
    description: "Vector + hybrid search over indexed chunks, with indexing and deletion.",
    docs: "docs/AZURE_AI_SEARCH.md",
    key: "azure_ai_search",
    label: "Azure AI Search",
  },
  {
    configVars: ["AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT", "AZURE_DOCUMENT_INTELLIGENCE_KEY", "DOCUMENT_PARSER"],
    description: "Layout / OCR extraction for scanned PDFs (parser: azure_di).",
    docs: "docs/AZURE_DOCUMENT_INTELLIGENCE.md",
    key: "azure_document_intelligence",
    label: "Azure Document Intelligence",
  },
  {
    configVars: ["AZURE_ML_WORKSPACE", "AZURE_ML_ENDPOINT_URL", "AZURE_ML_ENDPOINT_KEY"],
    description: "Managed online endpoints for embeddings and ML jobs (REST, no SDK).",
    docs: "docs/AZURE_MACHINE_LEARNING.md",
    key: "azure_ml",
    label: "Azure Machine Learning",
  },
  {
    configVars: ["AZURE_BLOB_ACCOUNT_URL", "AZURE_BLOB_CONTAINER", "AZURE_BLOB_ACCOUNT_KEY"],
    description: "Object storage for uploaded documents (Entra ID preferred).",
    docs: "docs/AZURE_STORAGE.md",
    key: "azure_blob_storage",
    label: "Azure Blob Storage",
  },
  {
    configVars: ["AZURE_KEY_VAULT_URL"],
    description: "Secret storage for provider keys (env vars win; Key Vault is the fallback).",
    docs: "docs/AZURE_KEY_VAULT.md",
    key: "azure_key_vault",
    label: "Azure Key Vault",
  },
  {
    configVars: ["AZURE_SQL_CONNECTION_STRING"],
    description: "Managed SQL Server for the read-only SQL agent.",
    docs: "docs/AZURE_DATA_SERVICES.md",
    key: "azure_sql",
    label: "Azure SQL",
  },
  {
    configVars: ["AZURE_COSMOSDB_ENDPOINT", "AZURE_COSMOSDB_KEY", "AZURE_COSMOSDB_NAME", "AZURE_COSMOSDB_CONTAINER_NAME"],
    description: "LangGraph checkpointer for agent conversation state (lazy adapter).",
    docs: "docs/AZURE_DATA_SERVICES.md",
    key: "cosmos_db",
    label: "Cosmos DB",
  },
  {
    configVars: ["APPLICATIONINSIGHTS_CONNECTION_STRING"],
    description: "Logs, metrics and traces via OpenTelemetry (no-op when unconfigured).",
    docs: "docs/AZURE_MONITORING.md",
    key: "azure_monitor",
    label: "Azure Monitor",
  },
  {
    configVars: ["AZURE_CONTENT_SAFETY_ENDPOINT", "AZURE_CONTENT_SAFETY_KEY"],
    description: "Optional content-safety checks on prompts/outputs.",
    docs: "docs/AZURE_SECURITY_AND_RBAC.md",
    key: "azure_content_safety",
    label: "Azure Content Safety",
  },
  {
    configVars: ["AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"],
    description: "Optional speech services (not wired into a UI flow yet).",
    docs: "docs/AZURE_ARCHITECTURE.md",
    key: "azure_speech",
    label: "Azure Speech",
  },
];

const UNKNOWN_HEALTH: AzureServiceHealth = {
  configured: false,
  enabled: false,
  error: "Backend health endpoint unavailable — status unknown.",
  healthy: null,
  last_checked: null,
  mode: "unknown",
};

/** Backend service keys differ from the display keys in places; map them. */
const KEY_ALIASES: Record<string, AzureServiceKey> = {
  ai_search: "azure_ai_search",
  blob: "azure_blob_storage",
  content_safety: "azure_content_safety",
  cosmos: "cosmos_db",
  ml: "azure_ml",
  monitor: "azure_monitor",
  speech: "azure_speech",
};

function normalizeHealth(data: unknown): AzureHealthResponse | null {
  if (!data || typeof data !== "object") return null;
  const raw = data as Record<string, unknown>;
  const services: Partial<Record<AzureServiceKey, AzureServiceHealth>> = {};
  if (raw.services && typeof raw.services === "object") {
    if (Array.isArray(raw.services)) {
      for (const entry of raw.services as Record<string, unknown>[]) {
        if (entry && typeof entry.service === "string" && typeof entry.key === "string") {
          const key = (entry.key as string) as AzureServiceKey;
          services[key] = {
            configured: Boolean(entry.configured),
            enabled: Boolean(entry.enabled),
            error: typeof entry.error === "string" ? entry.error : null,
            healthy: typeof entry.healthy === "boolean" ? entry.healthy : null,
            last_checked: typeof entry.last_checked === "string" ? entry.last_checked : null,
            mode: typeof entry.mode === "string" ? entry.mode : null,
          };
        }
      }
    } else {
      for (const [rawKey, value] of Object.entries(raw.services as Record<string, unknown>)) {
        if (value && typeof value === "object") {
          const v = value as Record<string, unknown>;
          const key = (KEY_ALIASES[rawKey] ?? rawKey) as AzureServiceKey;
          services[key] = {
            configured: Boolean(v.configured),
            enabled: Boolean(v.enabled),
            error: typeof v.error === "string" ? v.error : null,
            healthy: typeof v.healthy === "boolean" ? v.healthy : null,
            last_checked: typeof v.last_checked === "string" ? v.last_checked : null,
            mode: typeof v.mode === "string" ? v.mode : null,
          };
        }
      }
    }
  }
  // Backend returns `deployment_profile` (local|azure-dev|azure-staging|azure-prod);
  // accept `profile` too for forward-compatibility.
  const profile =
    typeof raw.deployment_profile === "string"
      ? raw.deployment_profile
      : typeof raw.profile === "string"
        ? raw.profile
        : null;
  return { profile, services };
}

function healthBadge(health: AzureServiceHealth | undefined, endpointMissing: boolean) {
  if (endpointMissing || !health || health.healthy === null) {
    return (
      <Badge variant="secondary">
        <HelpCircle className="mr-1 h-3 w-3" aria-hidden="true" />
        Unknown
      </Badge>
    );
  }
  return health.healthy ? (
    <Badge variant="success">
      <CheckCircle2 className="mr-1 h-3 w-3" aria-hidden="true" />
      Healthy
    </Badge>
  ) : (
    <Badge variant="destructive">
      <XCircle className="mr-1 h-3 w-3" aria-hidden="true" />
      Unhealthy
    </Badge>
  );
}

export default function AzurePage() {
  const { user } = useAuth();
  const isAdmin = user?.is_admin === true || user?.role === "admin";
  const queryClient = useQueryClient();

  const health = useQuery({
    queryFn: async () => normalizeHealth(await api<unknown>("/api/v1/providers/azure-health")),
    queryKey: ["azure-health"],
    retry: false,
  });

  // The endpoint may not exist yet (backend V2 work in progress): a 404 or any
  // fetch failure means "unknown", not a page crash.
  const endpointMissing = health.isError;
  const endpointMessage =
    health.error instanceof ApiRequestError && health.error.status === 404
      ? "The backend health endpoint (GET /api/v1/providers/azure-health) does not exist yet — the backend V2 work has not landed it. All services are shown as Unknown."
      : "Could not reach the backend health endpoint — all services are shown as Unknown.";

  const profile = !endpointMissing && health.data?.profile ? health.data.profile : "Local";
  const isAzureProfile = profile.toLowerCase().startsWith("azure");

  const settings = useQuery({
    enabled: isAdmin,
    queryFn: () => api<ProviderSettingsResponse>("/api/v1/providers/settings"),
    queryKey: ["provider-settings"],
    retry: false,
  });
  const settingsUnavailable = settings.isError;

  const [llmProvider, setLlmProvider] = useState("");
  const [chatDeployment, setChatDeployment] = useState("");
  const [embeddingDeployment, setEmbeddingDeployment] = useState("");
  const [formMessage, setFormMessage] = useState<string | null>(null);

  useEffect(() => {
    if (settings.data) {
      setLlmProvider(settings.data.llm_provider ?? "");
      setChatDeployment(settings.data.chat_model ?? "");
      setEmbeddingDeployment(settings.data.embedding_model ?? "");
    }
  }, [settings.data]);

  const saveSettings = useMutation({
    mutationFn: () =>
      api<{ detail?: string; ignored_keys?: string[]; overrides?: Record<string, unknown> }>("/api/v1/providers/settings", {
        body: {
          azure_openai_chat_deployment: chatDeployment || undefined,
          azure_openai_embedding_deployment: embeddingDeployment || undefined,
          llm_provider: llmProvider || undefined,
        },
        method: "PUT",
      }),
    onError: (err) => {
      if (err instanceof ApiRequestError && err.status === 404) {
        setFormMessage("Backend settings endpoint unavailable — the form is disabled until PUT /api/v1/providers/settings exists.");
      } else {
        setFormMessage(`Could not save settings: ${err instanceof Error ? err.message : "unknown error"}.`);
      }
    },
    onSuccess: (data) => {
      const ignored = data.ignored_keys ?? [];
      if (ignored.length > 0) {
        setFormMessage(
          `Saved, but the backend ignored these keys (session-only overrides only): ${ignored.join(", ")}. Deployment names are configured server-side via environment variables.`,
        );
      } else {
        setFormMessage(data.detail ?? "Settings saved (session-only, not persisted).");
      }
      void queryClient.invalidateQueries({ queryKey: ["provider-settings"] });
    },
  });

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Cloud className="h-5 w-5" aria-hidden="true" />
            Azure Integrations
          </CardTitle>
          <CardDescription>
            Azure services wired into this deployment. Statuses are reported by the backend — this page never probes
            Azure directly and never handles secrets.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-3 text-sm">
          <span className="text-muted-foreground">Deployment profile:</span>
          <Badge variant={isAzureProfile ? "success" : "secondary"}>{profile}</Badge>
          <span className="text-muted-foreground">
            {isAzureProfile
              ? "Running against Azure-hosted services."
              : "Local profile — Postgres/pgvector, Redis and the mock provider by default."}
          </span>
          <span className="ml-auto">
            <Button disabled={health.isFetching} onClick={() => void health.refetch()} size="sm" variant="outline">
              <RefreshCw className="mr-1 h-3 w-3" aria-hidden="true" />
              Refresh
            </Button>
          </span>
        </CardContent>
      </Card>

      {endpointMissing && (
        <div role="alert" className="flex items-start gap-2 rounded-md border border-amber-500/50 bg-amber-500/10 px-3 py-2 text-sm">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
          <p>{endpointMessage}</p>
        </div>
      )}

      {health.isLoading ? (
        <LoadingSkeleton rows={6} />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {SERVICES.map((meta) => {
            const h = endpointMissing ? UNKNOWN_HEALTH : health.data?.services[meta.key];
            const shown: AzureServiceHealth = h ?? { ...UNKNOWN_HEALTH, error: "Not reported by the backend health endpoint." };
            return (
              <Card key={meta.key}>
                <CardHeader>
                  <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-base">
                    <span>{meta.label}</span>
                    {healthBadge(shown, endpointMissing)}
                  </CardTitle>
                  <CardDescription>{meta.description}</CardDescription>
                </CardHeader>
                <CardContent>
                  <dl className="grid gap-2 text-sm">
                    <div className="flex items-center justify-between gap-2">
                      <dt className="text-muted-foreground">Enabled</dt>
                      <dd className="font-medium">{endpointMissing ? "Unknown" : shown.enabled ? "Yes" : "No"}</dd>
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <dt className="text-muted-foreground">Configured</dt>
                      <dd>
                        {endpointMissing ? (
                          <Badge variant="secondary">Unknown</Badge>
                        ) : shown.configured ? (
                          <Badge variant="success">Configured</Badge>
                        ) : (
                          <Badge variant="warning">Unconfigured</Badge>
                        )}
                      </dd>
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <dt className="text-muted-foreground">Provider mode</dt>
                      <dd className="font-mono text-xs">{shown.mode ?? "—"}</dd>
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <dt className="text-muted-foreground">Last health check</dt>
                      <dd className="font-medium">{shown.last_checked ? formatDate(shown.last_checked) : "—"}</dd>
                    </div>
                    {shown.error && (
                      <div>
                        <dt className="text-muted-foreground">Error</dt>
                        <dd className="break-words text-sm text-destructive">{shown.error}</dd>
                      </div>
                    )}
                    <div>
                      <dt className="text-muted-foreground">Config variables</dt>
                      <dd className="break-all font-mono text-xs">{meta.configVars.join(", ")}</dd>
                    </div>
                    <div>
                      <dt className="text-muted-foreground">Docs</dt>
                      <dd className="font-mono text-xs">{meta.docs}</dd>
                    </div>
                  </dl>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Provider settings (admin only)</CardTitle>
          <CardDescription>
            Non-secret metadata only — deployment names and the active provider. Secrets are never shown or edited
            here; they are configured server-side via environment variables or Azure Key Vault. Changes apply to the
            running backend session only and are not persisted to disk.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {!isAdmin ? (
            <EmptyState
              title="Admin access required"
              description="Only administrators can edit provider settings. The service statuses above are visible to all signed-in users."
            />
          ) : settings.isLoading ? (
            <LoadingSkeleton rows={3} />
          ) : settingsUnavailable ? (
            <div role="alert" className="flex items-start gap-2 rounded-md border px-3 py-2 text-sm">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
              <p>Backend settings endpoint unavailable — the form is disabled until GET/PUT /api/v1/providers/settings exists.</p>
            </div>
          ) : (
            <form
              className="space-y-4"
              onSubmit={(e) => {
                e.preventDefault();
                setFormMessage(null);
                saveSettings.mutate();
              }}
            >
              <div className="grid gap-4 sm:grid-cols-3">
                <div className="space-y-1">
                  <label htmlFor="llm-provider" className="text-sm font-medium">Active LLM provider</label>
                  <Input
                    id="llm-provider"
                    list="llm-provider-options"
                    onChange={(e) => setLlmProvider(e.target.value)}
                    placeholder="mock"
                    value={llmProvider}
                  />
                  <datalist id="llm-provider-options">
                    <option value="mock" />
                    <option value="azure_openai" />
                    <option value="openai" />
                    <option value="ollama" />
                  </datalist>
                </div>
                <div className="space-y-1">
                  <label htmlFor="chat-deployment" className="text-sm font-medium">Azure OpenAI chat deployment</label>
                  <Input
                    id="chat-deployment"
                    onChange={(e) => setChatDeployment(e.target.value)}
                    placeholder="e.g. gpt-4o"
                    value={chatDeployment}
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="embedding-deployment" className="text-sm font-medium">Azure OpenAI embedding deployment</label>
                  <Input
                    id="embedding-deployment"
                    onChange={(e) => setEmbeddingDeployment(e.target.value)}
                    placeholder="e.g. text-embedding-3-large"
                    value={embeddingDeployment}
                  />
                </div>
              </div>
              <p className="text-xs text-muted-foreground">
                Current values are read from GET /api/v1/providers/settings. Deployment names may be ignored by the
                backend if its settings endpoint only accepts session-only overrides — the response will say so.
              </p>
              <div className="flex items-center gap-3">
                <Button disabled={saveSettings.isPending} type="submit">
                  {saveSettings.isPending ? "Saving…" : "Save settings"}
                </Button>
                {formMessage && (
                  <p role="status" className="text-sm text-muted-foreground">
                    {formMessage}
                  </p>
                )}
              </div>
            </form>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
