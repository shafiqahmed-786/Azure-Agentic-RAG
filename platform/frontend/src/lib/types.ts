export interface User {
  id: string;
  email: string;
  full_name: string;
  role?: string;
  is_admin?: boolean;
  is_active?: boolean;
  is_superuser?: boolean;
  created_at?: string;
}

export interface AuthTokens {
access_token: string;
refresh_token: string;
  token_type: string;
}

export interface Workspace {
  id: string;
  name: string;
  slug?: string;
  description?: string | null;
  owner_id?: string;
  created_at?: string;
}

export interface WorkspaceMember {
  id: string;
  workspace_id?: string;
  user_id: string;
  email?: string;
  full_name?: string;
  role: string;
}

export interface KnowledgeBase {
  id: string;
  name: string;
  description?: string | null;
  workspace_id: string;
  retrieval_config?: Record<string, unknown>;
  document_count?: number;
  created_at?: string;
}

export type DocumentStatus = "queued" | "processing" | "indexed" | "failed";

export interface DocumentItem {
  id: string;
  filename: string;
  knowledge_base_id: string;
  workspace_id?: string;
  status: DocumentStatus;
  content_type?: string | null;
  size_bytes?: number | null;
  page_count?: number | null;
  version?: number | null;
  error_message?: string | null;
  created_at?: string;
}

export interface IngestionJob {
  id: string;
  document_id: string;
  status: string;
  progress?: number | null;
  error_message?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  created_at?: string;
  updated_at?: string;
}

/** Backend CitationOut: text (not snippet), document_name filled in by the chat router. */
export interface Citation {
  chunk_id?: string | null;
  document_id?: string | null;
  document_name?: string | null;
  page_number?: number | null;
  text: string;
  score?: number | null;
}

/** Backend AgentRunOut (chat) — no id/created_at. */
export interface AgentRunSummary {
  agent_name: string;
  status: string;
  output_text?: string;
  latency_ms: number;
  trace_id?: string;
}

export interface ChatResponse {
  answer: string;
  citations: Citation[];
  agent_runs: AgentRunSummary[];
  trace_id: string;
  latency_ms: number;
  conversation_id?: string;
}

export interface Conversation {
  id: string;
  title?: string | null;
  workspace_id?: string | null;
  knowledge_base_id?: string | null;
  user_id?: string;
  created_at?: string;
  updated_at?: string;
}

export interface ChatMessageItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  agent_runs?: AgentRunSummary[];
  trace_id?: string;
  created_at?: string;
}

/** Backend agent-runs list item: no created_at / input; has output_text, tokens_used. */
export interface AgentRun {
  id: string;
  trace_id: string;
  agent_name: string;
  status: string;
  output_text?: string | null;
  latency_ms?: number | null;
  tokens_used?: number | null;
  conversation_id?: string | null;
}

/** Backend RetrievalChunkOut. */
export interface RetrievalResult {
  chunk_id: string;
  document_id?: string | null;
  document_name?: string | null;
  text: string;
  score: number;
  page_number?: number | null;
}

export interface RetrievalResponse {
  chunks: RetrievalResult[];
  mode: string;
  latency_ms: number;
}

export interface RetrievalCompareResult {
  mode: string;
  results: RetrievalResult[];
}

/** Backend EvalDatasetOut: no description / question_count / created_at. */
export interface EvalDataset {
  id: string;
  workspace_id: string;
  name: string;
  question_count?: number;
  created_at?: string;
}

export interface EvalQuestion {
  id: string;
  dataset_id: string;
  question: string;
  reference_answer?: string | null;
  expected_sources?: string[];
}

/** Backend EvalRunOut: no metrics / results / knowledge_base_id. */
export interface EvalRun {
  id: string;
  dataset_id: string;
  config?: Record<string, unknown>;
  status: string;
  created_at?: string;
}

export interface EvalResultOut {
  id: string;
  eval_run_id: string;
  question_id: string;
  answer: string;
  faithfulness?: number | null;
  answer_relevancy?: number | null;
  context_precision?: number | null;
  context_recall?: number | null;
  citation_coverage?: number | null;
  latency_ms?: number | null;
  tokens_used?: number | null;
}

/** Display model built by joining an EvalResultOut with its EvalQuestion. */
export interface EvalQueryResult {
  question: string;
  expected_answer?: string | null;
  answer?: string | null;
  score?: number | null;
  faithfulness?: number | null;
  answer_relevancy?: number | null;
  context_precision?: number | null;
  context_recall?: number | null;
  latency_ms?: number | null;
}

/** Backend AnalyticsOut. */
export interface AnalyticsOverview {
  counts: { conversations: number; messages: number; documents: number; agent_runs: number };
  avg_latency_ms?: number | null;
  error_rate?: number | null;
  total_tokens: number;
  ingestion: { total: number; completed: number; failed: number };
}

export interface AnalyticsTimeseriesItem {
  day: string;
  runs: number;
  avg_latency_ms?: number | null;
}

/** Backend GET /providers returns {active_provider, providers: [...]}. */
export interface ProviderStatus {
  provider: string;
  configured: boolean;
  detail?: string;
}

export interface ProvidersResponse {
  active_provider: string;
  providers: ProviderStatus[];
}

/** Backend GET /health (root): {status, provider, database, redis}. */
export interface HealthStatus {
  status: string;
  provider?: string;
  database?: string;
  redis?: string;
  version?: string;
  uptime_seconds?: number;
  [key: string]: unknown;
}

export interface ApiError {
  detail: string;
}

/** Backend GET /api/v1/providers/azure-health (V2): per-service health. */
export type AzureServiceKey =
  | "azure_openai"
  | "azure_ai_search"
  | "azure_document_intelligence"
  | "azure_ml"
  | "azure_blob_storage"
  | "azure_key_vault"
  | "azure_sql"
  | "cosmos_db"
  | "azure_monitor"
  | "azure_content_safety"
  | "azure_speech";

export interface AzureServiceHealth {
  enabled: boolean;
  configured: boolean;
  /** null = health unknown (not checked, or the check did not run). */
  healthy: boolean | null;
  last_checked?: string | null;
  mode?: string | null;
  error?: string | null;
}

export interface AzureHealthResponse {
  /** Deployment profile: "local" | "azure-dev" | "azure-staging" | "azure-prod" (backend field `deployment_profile`). Absent = unknown. */
  profile?: string | null;
  services: Partial<Record<AzureServiceKey, AzureServiceHealth>>;
}

/** Backend GET /api/v1/providers/settings (V1, session-only overrides). */
export interface ProviderSettingsResponse {
  llm_provider: string;
  chat_model?: string;
  embedding_model?: string;
  chunk_size?: number;
  chunk_overlap?: number;
  max_upload_mb?: number;
  runtime_overrides_session_only?: Record<string, unknown>;
  note?: string;
}
