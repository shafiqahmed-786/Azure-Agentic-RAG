# Agentic RAG Studio — Frontend (Enterprise Edition)

Next.js 14 (App Router) + TypeScript (strict) + Tailwind CSS + hand-written
shadcn-style UI components. Talks to the backend API described in
`../backend` via `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`).

## Quick start

```bash
npm install
cp .env.example .env.local   # adjust NEXT_PUBLIC_API_URL if needed
npm run dev                  # http://localhost:3000
```

## Scripts

| Command            | What it does                          |
| ------------------ | ------------------------------------- |
| `npm run dev`      | Development server                    |
| `npm run build`    | Production build (standalone output)  |
| `npm start`        | Serve the production build            |
| `npm run lint`     | ESLint (`next/core-web-vitals`)       |
| `npm run typecheck`| `tsc --noEmit`                        |

## Pages

- `/login`, `/register` — auth (Bearer token in `localStorage["ars_token"]`,
  refresh token in `localStorage["ars_refresh"]`; 401 triggers one refresh,
  then redirects to `/login`).
- `/dashboard` — analytics stat cards, recent conversations, knowledge bases.
- `/workspaces` — list/create/select, member list + role badges, invite form.
- `/knowledge-bases` — CRUD, filtered by workspace.
- `/documents` — multi-file upload (`.pdf/.txt/.md/.docx/.csv`, 50 MB max),
  status badges, delete, re-index, search, metadata (pages, version, size).
- `/chat` — SSE streaming, markdown answers, citation chips opening a source
  preview, agent execution timeline, copy, regenerate, stop.
- `/agents` — agent run history, filter by trace ID.
- `/playground` — retrieval search (dense/BM25/hybrid, top K, threshold) and
  side-by-side mode comparison.
- `/evaluation` — datasets, run eval, aggregate metrics, per-query results.
- `/analytics` — query volume, latency, token usage, ingestion, error rate.
- `/settings` — provider status + backend health (read-only; providers are
  configured server-side via environment variables).
- `/profile`, `/admin` — profile (read-only) and admin user list (admins only).

## Notes / known gaps

- **Feedback is local-only.** The API contract has no `/chat/feedback`
  endpoint (the backend was not yet written when this frontend was built), so
  the thumbs up/down in chat only store state in the browser. The code says so
  in a comment in `src/components/ChatMessage.tsx`. If the backend adds a
  feedback endpoint, wire it there.
- **`/users` for admin** is not in the task's endpoint list; the admin page
  calls `GET /api/v1/users` and shows an honest error/empty state if the
  backend does not expose it. Confirm with the backend builder.
- **`/evaluations/datasets` creation** posts `{name, description}` only —
  the contract does not define how questions are added to a dataset, so there
  is no question-upload UI yet.
- The backend did not exist at build time, so the frontend was built strictly
  against the written API contract. If the backend's actual schemas drift
  (field names, pagination wrappers, error shapes), update `src/lib/types.ts`
  and `src/lib/api.ts` first — every page reads through those.

## Docker

```bash
docker build -t ars-frontend .
docker run -p 3000:3000 -e NEXT_PUBLIC_API_URL=http://localhost:8000 ars-frontend
```

Multi-stage build on `node:20-alpine`; the final image runs Next.js
standalone output as the non-root `nextjs` user.
