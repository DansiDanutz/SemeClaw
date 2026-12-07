# Changelog

All notable changes to SemeClaw will be documented in this file.

## [0.10.54] - 2026-12-07

### Changed

- Moved the last inline routes, the dashboard pages and state (`/`, `/agents`,
  `/tasks`, `/version`, `/api/state`, `/api/stats`), into
  `war_room/dashboard/routes/pages.py` (server.py breakup slice 20), with a new
  test that locks their behaviour. This completes the server.py breakup:
  server.py (1,663 lines, from 6,096) now holds app assembly, middleware,
  shared helpers and the `/ws` WebSocket; every HTTP route lives in
  `war_room/dashboard/routes/`. No route paths or behavior changed.
- Moved the loading-screen ad slides and Spotlight impression routes
  (`/api/meeting/loading-slides`, `/api/spotlight/impression`) into
  `war_room/dashboard/routes/ad_slides.py` (server.py breakup slice 19), with a
  new test that locks their behaviour. server.py at 1,745 lines (from 6,096 at
  the start of the breakup); no route paths or behavior changed.
- Moved the tenant cost routes (`/api/tenants/{id}/costs`, `/api/tenants/costs`)
  into `war_room/dashboard/routes/billing.py` next to the billing status they
  share a ledger with (server.py breakup slice 18), with a new test that locks
  their behaviour. server.py at 1,849 lines (from 6,096 at the start of the
  breakup); no route paths or behavior changed.
- Moved the pipeline-run routes (`/api/run`, `/api/demo/tasks`, `/api/logs`)
  and their background helpers into `war_room/dashboard/routes/runs.py`
  (server.py breakup slice 17), with a new test that locks their behaviour
  (no real pipeline is started). server.py at 1,887 lines (from 6,096 at the
  start of the breakup); no route paths or behavior changed.
- Moved the Telegram alert routes (`/api/alert-dan`, `/api/morning-brief`) and
  `_get_tg_creds` into the existing, previously empty
  `war_room/dashboard/routes/alerts.py` (server.py breakup slice 16), with a
  new test that locks their behaviour. server.py at 2,014 lines (from 6,096 at
  the start of the breakup); no route paths or behavior changed.
- Moved the agent skill registry routes (`/api/agents/skills`, `/{skill_id}`,
  `/api/meeting/agents`) into `war_room/dashboard/routes/skills.py` (server.py
  breakup slice 15), with a new test that locks their behaviour. server.py at
  2,136 lines (from 6,096 at the start of the breakup); no route paths or
  behavior changed.
- Moved Meeting Execute and builds (`/api/meeting/execute`,
  `/build/{slug}/{file}`, `/api/meeting/builds`) into
  `war_room/dashboard/routes/builds.py` (server.py breakup slice 14), with a
  new test that locks their behaviour. server.py at 2,254 lines (from 6,096 at
  the start of the breakup); no route paths or behavior changed.
- Moved the transcript exports (`/api/meetings/{name}/transcript.srt`,
  `.html`) and the replay/backfill routes (`/api/meeting/{id}/replay`,
  `/api/meeting/{id}/transcript`) into `war_room/dashboard/routes/transcripts.py`
  (server.py breakup slice 13), with a new test for the exports and backfill.
  server.py at 2,406 lines (from 6,096 at the start of the breakup); no route
  paths or behavior changed.
- Moved the meeting templates (`MEETING_TEMPLATES` and `/api/meeting/templates`,
  `/{id}`, `/{id}/use`) into `war_room/dashboard/routes/meeting_templates.py`
  (server.py breakup slice 12), with a new test that locks their behaviour.
  server.py at 2,606 lines (from 6,096 at the start of the breakup); no route
  paths or behavior changed.
- Moved the dead-letter-queue admin routes (`/api/admin/dlq`, `/{name}`,
  `/{name}/drain`) into `war_room/dashboard/routes/dlq_admin.py` (server.py
  breakup slice 11). `_DLQ_REGISTRY` stays in server.py. server.py at 2,765
  lines (from 6,096 at the start of the breakup); no route paths or behavior
  changed.
- Moved the webhook, live-event and share-link routes (`/api/events`,
  `/api/webhooks`, `DELETE /api/webhooks/{id}`, `/api/meetings/{name}/share`,
  `/share/{token}`) into `war_room/dashboard/routes/webhooks.py` (server.py
  breakup slice 10), with a new test that locks their behaviour. The stores and
  `_dispatch_webhook` stay in server.py. server.py at 2,841 lines (from 6,096
  at the start of the breakup); no route paths or behavior changed.
- Moved the Paperclip adapter routes (`/api/paperclip/agent-card`, `trigger`,
  `agents`, `agent/{id}`) into `war_room/dashboard/routes/paperclip.py`
  (server.py breakup slice 9), with a new test that locks their behaviour.
  server.py at 2,982 lines (from 6,096 at the start of the breakup); no route
  paths or behavior changed.
- Extracted the dashboard Task Meeting (live engine, script generation,
  history, answer/comment, `/api/task-meeting*`) into
  `war_room/dashboard/routes/task_meetings.py` (server.py breakup slice 8).
  server.py at 3,207 lines (from 6,096 at the start of the breakup).
- Extracted the live meeting surface (`/api/meeting/inject`, `GET /api/meeting`,
  `/api/meeting/say`, `/api/meeting/ai-respond`) into
  `war_room/dashboard/routes/meeting_live.py` (server.py breakup slice 7), and
  dropped ~85 lines of commented-out embed routes already served by
  `routes/embed.py`. server.py at 3,820 lines (from 6,096 at the start of the
  breakup); no route paths or behavior changed.
- Extracted the meeting Q&A surface (`/api/meeting/redirect`, `replan`,
  `finalize`) into `war_room/dashboard/routes/meeting_qa.py` (server.py
  breakup slice 6). server.py at 4,210 lines (from 6,096 at the start of the
  breakup); no route paths or behavior changed.
- Extracted the meeting media surface (`/api/meeting/script`, `audio`, `list`,
  `pin`, `unpin`) plus the shared retention/audio-cache helpers
  (`_find_report`, `_prune_old`, `_build_meeting_mp3`, the meeting/report
  dirs) into `war_room/dashboard/routes/meeting_media.py` (server.py breakup
  slice 5); `routes/reports.py` now imports those helpers from their new home.
  server.py at 4,426 lines (from 6,096 at the start of the breakup); no route
  paths or behavior changed.

### Fixed

- The meeting loading screen no longer gets a 503 on installs without Supabase
  or an external ads server. The in-process AdClaw answers 503 (rather than
  raising) when Supabase is not configured, and `/api/meeting/loading-slides`
  only fell back to the local slides on an exception; it now also falls back
  when AdClaw's answer is not a 200.
- Meeting script, audio and transcript routes no longer answer 500 when the
  server is started the production way (`uvicorn war_room.dashboard.server:app`
  in the Docker image, or `semeclaw war-room`). They imported `meeting_skill`
  by bare name, which only resolves when the dashboard folder is on the import
  path; they now import `war_room.dashboard.meeting_skill`. A new test runs the
  routes in a fresh interpreter without that folder on the path.
- The dashboard's Task Meeting works again. `routes/meetings.py` had taken over
  `POST /api/meeting/task` and `GET /api/meeting/history/{id}` for the Telegram
  bridge with an engine that sends no live events, so the dashboard stage stayed
  empty and history, Answer and Comment found nothing. The dashboard now starts
  meetings at `POST /api/task-meeting/start` and reads them at
  `GET /api/task-meeting/history/{id}`; Telegram keeps `/api/meeting/task`.
- `/metrics` and the per-tenant cost endpoints now see every counter: server.py
  kept its own copy of the metrics registry and cost ledger, so questions asked,
  meetings finalized and webhooks fired never reached `/metrics`, and TTS usage
  recorded by the voice routes (since 0.10.52) never reached
  `/api/tenants/{id}/costs`. There is now a single shared registry.
- Extracted routers now honor the `WAR_ROOM_DIR` data-dir override like
  `server.py` does (they previously read the package tree), while bundled
  resources and version metadata stay on the checkout root.
- `server.py` loads as a single module instance whether started via
  `python server.py`, imported as `server`, or via the package path;
  previously extracted routes could see a second copy (fleet health
  broadcasts reached no WebSocket clients under `python server.py`).

## [0.10.53] - 2026-09-30

### Changed

- Extracted the agent-fleet surface (`/api/agent/run-start`, `run-complete`,
  `health/probe`, `health`, `history/{agent_name}`) plus the droplet
  connectivity-probe machinery and its background loop into
  `war_room/dashboard/routes/fleet.py` (server.py breakup slice 4).
  server.py now 4,757 lines (from 6,096 at the start of the breakup);
  no route paths or behavior changed.

## [0.10.52] - 2026-08-27

### Changed

- Extracted the voice surface (`/api/tts`, `/api/stt`, `/api/voices/map`,
  `/api/voices/clone`) plus the voice engine (default speaker map, ElevenLabs
  key/model/voice-id cache, per-tenant overrides, text naturalizer) from
  `server.py` into `war_room/dashboard/routes/voice.py` — first slice of the
  server.py breakup (improvement goal 3.1). ~550 lines removed from the
  monolith; no route paths or behavior changed.
- Extracted the reports surface (`GET/POST/DELETE /api/reports`,
  `/api/reports/content`, `/api/reports/upload`) into
  `war_room/dashboard/routes/reports.py` (slice 2), replacing the stub.
  Shared report/meeting helpers stay in `server.py` until the meeting
  surface is extracted. Monolith now 5,363 lines (from 6,096).

### Removed

- Dead voice-era code orphaned by the multi-lingual removal: the unused
  edge-tts `_AGENT_VOICES` table, `_DEFAULT_TTS`, `_AGENT_GENDER`, and
  `_LANG_VOICE_MAP` (zero references).
- Greptile code-review configuration (`greptile.json`) — the trial ended and
  the owner opted not to subscribe; CI (lint, format, coverage floor, full
  suite) and human review remain the merge gates. The Greptile GitHub App
  itself is uninstalled separately in repository settings.
- Two unreachable function bodies left behind by earlier route extractions
  (`api_agent_manifest`, `api_board` — their `@app` decorators were commented
  out with "MOVED to routes/…" markers but ~200 lines of dead body remained;
  the live versions in `routes/agents.py` and `routes/health.py` serve the
  requests). Monolith now 5,161 lines.

## [0.10.51] - 2026-08-26

### Added

- Release-integrity hardening in the daily-release pipeline: releases are now
  gated on the full lint + test suite, skipped entirely when nothing
  substantive changed since the last tag, and the published update manifest
  carries the sha256 of the exact release ZIP so clients can verify downloads.
- `scripts/semeclaw-improvement-goal.md` — persistent improvement goal tracking
  the 2026-08-26 engineering review findings (SC-01…SC-13) across four phases.
- Release-time verification that the deployed update manifest actually
  advertises the new release with a non-empty checksum (the stuck-manifest
  failure mode previously went unnoticed for months).
- Coverage floor in CI: the full suite now runs under `pytest --cov` with
  `--cov-fail-under=54` (measured 55% at introduction) so coverage can only
  ratchet upward.
- Dashboard config is read once: the duplicated environment block in
  `server.py` (which re-read `SEMECLAW_API_KEY`/`FRAME_ANCESTORS`/`TENANT_ID`/
  `PUBLIC_URL` with different normalization and silently shadowed the first
  read) is collapsed into a single normalized source; the CORS middleware
  now uses it too.

### Removed

- The per-PR version-bump gate (`scripts/check_version_bumped.sh`). Version
  assignment is now centralized in the daily-release pipeline, which promotes
  `## [Unreleased]` changelog sections, refreshes the README badge, and can
  never race an open PR for version numbers. See `VERSIONING.md`.

### Fixed

- Repair the update manifest's stuck `version` field (frozen at 0.7.14 since the
  daily-release sed only matched when it equaled the pyproject version) by
  syncing it to the currently published release and making the workflow's
  replacement pattern-based so it cannot wedge again.
- Server boot no longer crashes when the AdClaw import fails (the fallback
  logged through a `logger` name that did not exist yet at import time).
- Posting a user comment into a live meeting no longer raises `NameError` —
  the broadcast iterated a `_ws_clients` variable that never existed; it now
  goes through the shared WebSocket manager like every other route.
- Webhook fail-closed tests no longer monkey-patch `os.environ.get` globally,
  which had redirected the v1 data dir into the repository working tree and
  sprayed audit shards into the repo root.

### Changed

- `pytest`/`pytest-asyncio` moved out of the production dependency set into the
  dev group; installers of the package no longer receive test tooling.
- Ruff's `F821` (undefined name) is enforced globally again — it immediately
  caught the two latent `NameError` crashes above; the fixture exemption is now
  scoped to test directories only.
- Removed the stale `ad-semeclaw.bak.1776944225/` Vercel build backup;
  gitignored the runtime `audit/` data roots.

### Security

- Upgrade locked `cryptography` 49.0.0 → 50.0.0 (PYSEC-2026-3552) and
  `h2` 4.4.0 → 4.4.1 (PYSEC-2026-3628); `pip-audit` now reports no known
  vulnerabilities in the default dependency set.
- The remaining advisory (`chromadb` 1.1.1, PYSEC-2026-311) has no fixed
  release and stays quarantined in the optional CrewAI extra, outside the
  default install, as documented in 0.10.16.


## [0.10.35] - 2026-08-11

### Added

- Mac Studio ops goal prompt (`scripts/mac-studio-ops-goal.md`) — version-controlled
  copy of the persistent audit/repair/secure/organize goal for a local Claude Code
  session on the Mac Studio.
- Launcher script (`scripts/run_mac_studio_goal.sh`) that unsets the stale
  `ANTHROPIC_*` overrides for the launched process and starts an interactive
  Claude Code session with the goal prompt.


## [0.10.23] - 2026-07-31

### Security

- Route advertiser API calls through live Supabase session bearers and fail expired or revoked sessions back to login.
- Require explicit tier-specific Stripe prices so checkout and invoice fulfillment share one unambiguous allowlist.
- Make monthly and annual invoice fulfillment atomic and idempotent by immutable invoice ID.
- Make paid draft debit and result persistence atomic and recoverable by client request UUID.
- Gate deployment on the supervised Supabase migration and document its complete prerequisite order.
- Remove the obsolete Quick Tunnel default and retain authenticated backend generation as the authority boundary.


## [0.10.16] - 2026-07-25

### Security

- Refreshed the locked production dependency graph to patched releases and
  verified the frozen default set has no known vulnerabilities.
- Quarantined the optional CrewAI integration from the default production
  install while its required ChromaDB release remains affected by an unfixed
  pre-authentication code-injection advisory.

## [0.10.0] - 2026-07-11

### Added

- Inbound phone calls answered by voice agents: point a Twilio number's
  Voice webhook at `POST /api/assistant/twilio/inbound/{agent_id}` and the
  agent built in `/voice-builder` picks up with its greeting, persona,
  knowledge, and guardrails. Follow-up turns reuse the existing
  `<Gather speech>` loop; the builder UI shows each agent's webhook URL.

## [0.9.0] - 2026-07-10

### Added

- Voice Agent Builder: no-code voice agents with browser test calls.
  New `/voice-builder` UI plus `/api/voice-agents` CRUD and
  `/api/voice-agents/{id}/respond` chat-turn endpoint that runs the
  free-model waterfall and returns a ready-to-play `/api/tts` URL in
  the agent's assigned voice. Writes are bearer-gated via the existing
  `_PROTECTED_WRITE_PATHS` middleware; manifest, INTEGRATION.md, and
  CLAUDE.md document the new surface.
- Digital Assistant: port of DansiDanutz/DigitalAssistant's core into
  SemeClaw. New `/assistant` UI and `/api/assistant/*` endpoints —
  multilingual chat with per-session subject/mission, slash commands
  (`/lang /subject /remember /recall /call /end`), long-term memory with
  transcript archiving + LLM summaries, knowledge search over rolling
  research reports (plus optional `SEMECLAW_VAULT_DIR`), and real
  outbound phone calls via Twilio `<Gather speech>` webhooks with
  `X-Twilio-Signature` validation. WhatsApp/Asterisk channels remain in
  the original repo.

## [0.8.33] - 2026-05-13

### Changed

- Limited Dependabot automation to GitHub Actions so scheduled maintenance
  stays green while Python dependency upgrades remain release-managed.
- Relaxed the version-bump gate for docs and repository-maintenance files so
  action update PRs can pass without pretending they change the Python package.

### Fixed

- Reset the billing flush timer in the DLQ test so full-suite runtime cannot
  opportunistically flush one usage record before the assertion.

## [0.8.32] - 2026-05-13

### Changed

- Added Dependabot coverage for GitHub Actions and `uv` dependencies.
- Hardened workflow configuration with explicit permissions, concurrency
  cancellation, and job timeouts.
- Added repository-wide editor defaults, file normalization rules, and a
  pull request checklist for release and verification hygiene.

## [0.8.31] - 2026-05-13

### Changed

- Updated GitHub Actions workflow dependencies to current Node 24-compatible
  majors across CI, release, daily release, deploy updates, and credit sync.

## [0.8.30] - 2026-05-13

### Fixed

- Completed the remaining ruff cleanup pass across `cli/`, `coordinator/`,
  `evals/`, `kpis/`, `scripts/`, `sentinel/`, `integrations/`, and `tests/`
  after the v1.0.0-rc1 sweep.
- Removed unused imports, normalized import ordering, split multi-import
  lines, and dropped pointless f-string prefixes using the existing ruff
  configuration.
- Made the GitHub adapter respect explicit empty `repo` and `token` values
  instead of falling back to environment variables, keeping offline health
  checks deterministic.

## [1.0.0-rc1] - 2026-05-11

### Added — v1 production surface

A self-contained `war_room/v1/` package mounted onto the existing
dashboard. The v1 surface is multi-tenant, billable, and ready to accept
third-party subscriptions (NERVIX, Paperclip, direct).

- **Tenants CRUD** (`/api/tenants`) with hashed API keys, soft-delete,
  plan changes, plan limits, and per-tenant audit attribution.
- **Audit middleware** with SHA-256 body hashing (never raw bytes),
  date-sharded JSONL log, retention GC (`/api/admin/audit/gc`),
  CSV export (`/api/admin/audit.csv`).
- **DLQ replay** with concurrent-append preservation and per-kind
  handlers (`tasks_post`, `tasks_patch`, `webhook_delivery`,
  `billing_usage`).
- **Stripe metered billing** — customer provisioning, batched 60-second
  flush, HMAC webhook verification, `invoice.payment_failed` → suspend,
  `customer.subscription.updated` → plan change, fail-safe DLQ when
  keys absent.
- **Plan-quota middleware** — 402 with `Retry-After` and
  `X-SemeClaw-Quota` headers, SSE `quota_blocked` event, X-Tenant-Id
  attribution under the admin key.
- **Convergence-scored interventions** — `intervene()` returns a
  convergence payload (score, agreement, overlap, reason, early_commit)
  and `early_commit=True` commits before turn 3 on a clear agreement.
- **Inline citations** on dialog lines with URL trailing-punctuation
  stripping and per-agent provenance.
- **Adapters** (Discord, Linear, Notion, Jira) — uniform
  `probe/ingest/writeback` contract registered via `adapters.REGISTRY`.
- **Outbound webhooks** (`/api/v1/webhooks`) with HMAC-SHA256 signed
  delivery and DLQ on transport/HTTP failures. The legacy
  `_dispatch_webhook` bridges into the v1 dispatcher so every
  dashboard lifecycle event reaches tenant subscriptions automatically.
- **Health aggregator** (`/api/v1/health`) covering data-dir
  writability, adapter probe status, billing config, DLQ depth.
- **Spotlight ad rotation** with overrides and impression tracking.
- **SSE live admin** event stream.
- **Local task store** (`/api/v1/tasks`) for the zero-key demo path.
- **Vanilla-JS admin SPA** at `/admin`.

### Fixed

- `discord_adapter._message_to_task` no longer leaks the title slice
  into the description when leading whitespace or >120-char title.
- `storage.query_audit` returns strictly newest-first across daily
  shard boundaries.
- `dlq_replay.replay_dlq` snapshots under the per-path async lock so
  concurrent appends during replay are preserved (new `preserved`
  counter in the response).
- `dialog.compose_dialog` logs runtime citation failures instead of
  swallowing them silently.
- Webhook DLQ default path now anchors on
  `war_room.v1.storage.V1_DATA_DIR` so handler-writers and the replay
  endpoint always agree.

### Quality

- 121 v1 tests across 13 test files (unit, integration, HTTP smoke,
  edge-case regression, webhook bridge).
- Full ruff check + ruff format pass.
- All routes verified live against
  `war_room/dashboard/server.py` on port 8276.

## [0.8.10] - 2026-04-24

### Security — Close advertiser-owner auth bypass on 5 routes

Post-deploy audit of v0.8.9 production caught that 5 of the 17
`/api/advertiser/{advertiser_id}/*` routes accepted an advertiser id in
the URL path **without** calling `require_advertiser_owner`. With the
advertiser-auth middleware in audit mode (STRICT=0) this meant nothing;
with STRICT=1 it would be an auth bypass — anyone could act on any
advertiser id by omitting the bearer (or sending a mismatched one) since
the guard was never invoked.

Routes fixed:

- `GET  /api/advertiser/{advertiser_id}/special`           (line 731)
- `POST /api/advertiser/{advertiser_id}/apply-referral`    (line 775)
- `PATCH /api/advertiser/{advertiser_id}/slides/{id}/boost`     (line 792)
- `PATCH /api/advertiser/{advertiser_id}/slides/{id}/targeting` (line 814)
- `GET  /api/advertiser/{advertiser_id}/fetch-webpage`     (line 915)

`fetch-webpage` was the most exposed — SSRF was already mitigated by
`_resolve_and_check`, but without the owner guard it was effectively a
free public http(s) proxy and would have burned our egress.

### Added — Cross-cutting regression test

- `war_room/tests/test_advertiser_routes_guarded.py` parses
  `advertiser.py` directly and asserts that every route whose URL has
  `{advertiser_id}` calls `require_advertiser_owner` in its body. If a
  future contributor adds a new route and forgets the guard this test
  fails in CI instead of shipping silently.

## [0.8.9] - 2026-04-24

### Fixed — NERVIX test CI step no-ops when no tests exist

- `ci.yml`'s "Test — NERVIX platform" step hard-referenced
  `nervix_platform/tests/` which was never created, so pytest exited
  with code 4 ("file or directory not found") and failed the whole job.
- Step now guards with `[ -d nervix_platform/tests ] && compgen -G
  "nervix_platform/tests/test_*.py"` and prints a clear skip message
  when the directory is empty / missing. Restores a green CI while the
  NERVIX test suite is still being built out.

## [0.8.8] - 2026-04-24

### Fixed — CI lint job + missing runtime dep + flaky tests

- **`[dependency-groups]` dev in `pyproject.toml`** with `ruff>=0.6` and
  `mypy>=1.11`. The v0.7.15 / v0.8.0 PR added `[tool.ruff]` config and a
  strict `uv run ruff check` step to `ci.yml` but never declared ruff as
  a dependency — the CI job failed in 13s with `error: Failed to spawn:
  ruff`. CI's `Install dependencies` step now uses
  `uv sync --frozen --group dev || uv sync --group dev`.
- **`prometheus-client>=0.20.0`** added to `[project] dependencies`.
  The v0.8.1 `/metrics` extension imports `prometheus_client` and
  degrades to a stub when the library is missing; the dep was never
  declared, so production `/metrics` responses returned
  `# prometheus_client not installed - metrics disabled.` instead of the
  new Counter/Gauge/Histogram registry the PR promised.
- **`war_room/tests/test_adapters.py::test_health_no_token`** — assertion
  updated to tolerate the new combined error string
  `"TELEGRAM_BOT_TOKEN / SEMECLAW_BOT_TOKEN not set"` the adapter emits.
- **`war_room/tests/test_health_deep.py`** — fixture now force-clears
  `SUPA_URL` / `SUPA_KEY` / `STRIPE_SECRET_KEY` on the deps module after
  reload. Previously the test relied on the env being bare, which meant
  any dev with a local `.env` saw a false failure (`load_dotenv()`
  repopulated the vars before `_check_supabase` read them).
- **`war_room/tests/test_version_policy.py`** — removed unused `pytest`
  import (ruff F401).
- Regenerated `uv.lock` against the new dep set.

## [0.8.7] - 2026-04-24

### Added — Order-independent shared-httpx test

- `war_room/tests/test_shared_http_client.py::test_tasks_db_uses_shared_client`
  was flaky in full-suite order because it reloaded the `_db` module.
  Rewritten as self-contained with direct `monkeypatch.setattr` on
  module symbols. Now order-independent.

## [0.8.6] - 2026-04-24

### Added — DLQ admin endpoints (/api/admin/dlq)

- `GET /api/admin/dlq` — list every registered DLQ with path, existence,
  size in bytes, and line count.
- `GET /api/admin/dlq/{name}?head=N&tail=M` — return up to `head` top
  entries and/or `tail` bottom entries parsed from the JSONL. Safe cap
  of 500 lines per side.
- `POST /api/admin/dlq/{name}/drain` — renames the DLQ file aside with a
  `.drained-<ts>` suffix. Does NOT attempt automatic replay — entries
  require human judgement or a DLQ-kind-specific handler.
- New `_semeclaw_admin_gate` middleware: `/api/admin/*` is bearer-gated
  on *every* method (including GET), separate from the existing
  write-only gate. If `SEMECLAW_API_KEY` is unset the endpoint returns
  503 — an operator must explicitly configure it to access DLQs.
- Registry currently covers `adclaw` and `tasks` DLQs; extend by adding
  to `_DLQ_REGISTRY` in `server.py`.
- 6 unit tests: list/peek/drain happy paths, 401 without bearer, 404 on
  unknown name, 503 when `SEMECLAW_API_KEY` isn't set.

## [0.8.5] - 2026-04-24

### Added — Meeting replay API (/api/meeting/{id}/replay)

- `GET /api/meeting/{meeting_id}/replay?speed=N&cap=M` in server.py,
  adjacent to the transcript backfill endpoint shipped in v0.7.15.
- Reads the persisted per-meeting JSONL, reconstructs inter-event delays
  from `ts` / `viewed_at` / `at` fields (either numeric seconds or
  ISO-8601), and returns `frames=[{seq, delay_ms, event}, …]`. A client
  simply `await sleep(delay_ms/1000)` between frames to reproduce the
  pacing — speed multiplier divides the delay so a late viewer can
  "catch up" fast and then watch live.
- Without timestamps, frames default to an 80 ms steady gap — still
  watchable.
- Safety caps: `speed` clamped to [0.01, 50], `cap` clamped to [1, 10000].
- 4 unit tests cover frame timing, speed multiplier, unknown-meeting
  empty response, and the cap.

## [0.8.4] - 2026-04-24

### Added — Structured JSON logs + request-id correlation

- `war_room/utils/logging_config.py` — `setup_logging()` switches to JSON
  lines when `SEMECLAW_LOG_JSON=1` (otherwise keeps the existing human
  format). Fields: `ts`, `level`, `logger`, `message`, `request_id`, and
  `exc` if an exception was logged.
- Request-id contextvar + `_RequestIdFilter` so every `logger.*` call
  picks up the current request's id without threading it by hand.
- `_semeclaw_request_id` middleware honours an incoming `X-Request-ID`
  header or generates a 12-char hex id. Returned in the response header
  for client-side correlation.
- `SEMECLAW_LOG_LEVEL` (default `INFO`) also configurable via env.
- 5 unit tests cover id generation, contextvar round-trip, JSON payload
  shape, inbound-header honour, and auto-generation.

## [0.8.3] - 2026-04-24

### Added — Shared httpx.AsyncClient pool

- `war_room/utils/http_client.py` — process-wide shared `httpx.AsyncClient`
  pool keyed by `base_url`. Reuses connections so steady-state Supabase
  latency drops by 20-80 ms per call vs creating a new client per request.
- Connection pool sized generously (`max_connections=100`,
  `max_keepalive_connections=20`) so traffic bursts don't queue.
- `tasks/_db._supa_once` now delegates to `get_shared_client` instead of
  `async with httpx.AsyncClient(...)`.
- Server lifespan calls `close_shared_clients()` on shutdown so Fly's
  rolling deploys don't leak sockets.
- 4 new tests verify identity (same base_url → same client), isolation
  (different base_urls → different clients), recreate-after-close, and
  tasks/_db wiring.

## [0.8.2] - 2026-04-24

### Added — Deep health endpoint (/api/health/deep)

- `GET /api/health/deep` in `war_room/dashboard/routes/health.py`.
- Six subsystem checks: **supabase** (REST ping with 3s budget), **stripe**
  (`/v1/charges?limit=1` probe only if `STRIPE_SECRET_KEY` set), **tts**
  (env presence for ElevenLabs / edge-tts / Kokoro), **dlq** (reports
  adclaw and tasks DLQ sizes, degrades above `SEMECLAW_DLQ_WARN_BYTES`
  default 10 MiB), **disk** (`shutil.disk_usage` on
  `SEMECLAW_DATA_DIR`, degrades above 90% used), **version**.
- Response rolls up to `ok` / `degraded` / `down`. HTTP 503 only when at
  least one subsystem is truly `down`; `degraded` returns 200 so paging
  is operator choice.
- Shallow `/api/agent/health` kept unchanged so Fly's cheap healthcheck
  is unaffected.
- 3 unit tests cover shape, unconfigured-Supabase degradation, and DLQ
  byte reporting.

## [0.8.1] - 2026-04-24

### Added — Prometheus metrics — /metrics extension + counter wiring

- `war_room/dashboard/metrics.py` — new module that declares the full
  `prometheus_client` registry (Counters, Gauges, Histograms) with graceful
  fallback when `prometheus-client` isn't installed.
- `war_room/dashboard/routes/billing.py` `/metrics` endpoint now emits both
  Dan's hand-rolled `_METRICS` dict AND the `prometheus_client` registry,
  so a single Prometheus scrape covers everything.
- `war_room/dashboard/server.py` gains a metrics middleware that counts
  every HTTP response by method+status-class and records a per-path latency
  histogram (path truncated to 64 chars to avoid cardinality blowups).
  Instrumentation is best-effort — failures never break the response.
- `websocket_manager.py` bumps `semeclaw_ws_connections_active` on
  connect/disconnect and `semeclaw_meeting_broadcasts_total{type=...}` on
  every broadcast.
- `adclaw/server.py` increments `semeclaw_impressions_total{tenant_id}`
  and `semeclaw_dlq_appends_total{dlq}` on the hot impression path.
- `pyproject.toml`: `prometheus-client>=0.20.0` added.
- 4 new tests cover endpoint content, HTTP counter increment, public
  access, and the no-prom-client fallback path.

## [0.8.0] - 2026-04-24

### Added — versioning policy + CI enforcement

- `VERSIONING.md` documents the semver rules (patch/minor/major), how
  `scripts/bump_version.py` is used, and what CI enforces.
- `scripts/check_version_bumped.sh` fails a PR if `pyproject.toml`
  version equals `main`'s and any non-docs file was touched. Pure
  docs-only PRs are allowed through.
- CI: new "Enforce version bump" step runs on `pull_request` events.
  `fetch-depth: 0` added to the checkout so the script can diff against
  `origin/main`.
- Tests: `war_room/tests/test_version_policy.py` smoke-covers script
  existence, executability, VERSIONING.md headings, and CHANGELOG.md
  structure.

### Policy

From now on every PR bumps the version. `X-SemeClaw-Version` and
`/api/agent/manifest` stay meaningful.

## [0.7.15] - 2026-04-24

### Changed — lint/format tree-wide + CI ruff enforcement

- `pyproject.toml`: added `[tool.ruff]`, `[tool.ruff.lint]`, `[tool.mypy]`,
  and `[tool.pytest.ini_options]` config blocks.
- Applied `ruff check --fix` (247 auto-fixes: unused imports, import sort,
  `UP` modernisations, quoted annotations, f-string placeholders) and
  `ruff format` across `src/`, `war_room/`, `adclaw/`, `nervix_platform/`
  (102 files reformatted, 58 already clean).
- 11 pre-existing rule categories ignored in config with a comment pointing
  at the ratchet path. No strict-new-code rules were weakened.
- CI: `ruff check` and `ruff format --check` now fail the build if new
  code regresses. Previously both were run with `|| true`.

### Tests

- 395 passing, 4 pre-existing sandbox failures, 1 skipped (no regressions).

## [0.7.14] - 2026-04-24

### Added — Tasks system (Phases A → D)

- **Phase A — Tasks ingest + dialog v1**
  - `semeclaw_tasks`, `semeclaw_dialogs`, `semeclaw_interventions` Supabase tables
    plus `semeclaw_upsert_task`, `semeclaw_quota`, `semeclaw_enforce_retention` RPCs.
  - Adapters auto-discover tasks from Paperclip, Moltica, local JSON files,
    Claude Code workspace.
  - `compose_dialog()` produces 6-line meetings with deterministic templates
    (zero-key) or OpenRouter free models (Qwen3-Next-80B for agents).
  - 100-task per-tenant cap with oldest-archived-first GC.
  - Routes: `GET/POST /api/tasks`, `POST /api/tasks/sync`,
    `GET /api/tasks/quota`, `POST /api/tasks/gc`,
    `GET /api/tasks/{id}/dialog`, `POST /api/tasks/{id}/dialog`.

- **Phase B — Intervention loop + orchestrator + writeback**
  - 3-strike intervention engine (`war_room/tasks/intervene.py`).
    Each `comment` returns `{turn_index, agent_replies}`. Turn 3 triggers the
    SemeClaw orchestrator which emits a strict-JSON `{task_patch, rationale,
    dialog_brief}` (with deterministic fallback to `status=needs_review`).
  - Versioned dialogs with `superseded_by` pointer; v(n+1) auto-composed
    after orchestrator decision.
  - Writeback handlers (`war_room/tasks/writeback.py`):
    `paperclip` PATCH, `moltica` PATCH, `local` JSON rewrite, `claude_code`
    read-only by design.
  - Every dialog line carries an `audio_url` of the form
    `/api/tts?text=…&speaker=…&lang=en`.
  - Routes: `POST /api/tasks/{id}/intervene`, `GET /api/tasks/{id}/interventions`.
  - SemeClaw orchestrator agent definition at `war_room/agents/semeclaw.md`.

- **Phase C — Adapter discovery**
  - `GET /api/agents/adapters/{adapter_id}/agents` — discover agents
    inside a connected adapter workspace via env-templated path
    (`{workspace_id}` / `{company_id}` / `{tenant_id}`).
  - `GET /api/agents/adapters/status` per-adapter readiness probe.
  - 404 / 400 / 409+`missing_env` / 502 contract for clean UI error handling.

- **Phase D — Telegram bot + Tasks UI**
  - `POST /api/telegram/webhook` — drive the intervention loop from a
    Telegram chat. Verifies `X-Telegram-Bot-Api-Secret-Token` when
    `TELEGRAM_WEBHOOK_SECRET` is set. Commands: `/list`, `/help`,
    `/comment <task_id> <text>`, plus `<id_prefix>: <text>` shorthand.
    Replies with agent answers and orchestrator decision summary.
  - `GET /tasks` — premium-polish single-page UI:
    - Two-column layout with grouped task list (Needs review / In progress /
      Open / Done), search filter, status pills.
    - Dialog timeline with per-agent gradient avatars, role tags, voice
      play button per line.
    - Intervention thread with turn dots (filled / warning at turn 3),
      orchestrator decision card, JSON patch preview.
    - Sticky composer with Cmd+Enter shortcut, turn counter, contextual hint.
    - Modal-based task creation, toast notifications, skeleton loading,
      empty states with CTA.
    - Inter + JetBrains Mono typography, gradient brand mark.

### Added — OSS positioning

- New `AGENTS.md` at repo root: spec for AI coding agents (Claude Code,
  Codex, Cursor, Aider) to autonomously set up the repo after `git clone`.
- New `cli/doctor.py` with structured `--json` output: connectivity probe
  for DNS, dashboard, Supabase, OpenRouter, DuckDuckGo, every adapter.
- New CLI commands: `semeclaw tasks create/sync/list/dialog/comment/
  interventions/quota/gc`. Every command supports `--json`.
- `scripts/autonomous-setup-prompt.md`: copy-paste prompt for any AI agent.
- README rewritten end-to-end for OSS audience.
- New `docs/TASKS.md` with full lifecycle documentation.

### Fixed

- `cli/doctor.py` Windows cp1252 encoding crash (replaced `→` with `->`).
- `_probe_dashboard` falls back to `/api/agents` when `/version.json` is 404.
- DuckDuckGo HTTP 202 no longer marked as failure.
- `war_room/tasks/inbox/*.json` now gitignored (placeholder retained).
- README license badge corrected from "Proprietary" to MIT.

## [0.7.0] - 2026-04-20

### Added
- 6 external platform adapters: Paperclip, Multica, GitHub, Obsidian, Ollama, Telegram
- Telegram bot integration with command handlers (/run, /status, /board, /link, /help)
- Onboarding module: discovery, seed, sync
- Agent run history and health tracking
- Live comment injection during meetings
- Task-driven meeting system with LLM script generation
- Neural TTS via edge-tts (20+ unique voices)
- ElevenLabs Flash v2.5 premium voice layer
- Docker Compose support
- Fly.io deployment configuration

### Changed
- Migrated from PaperclipBridge to PaperclipAdapter
- Refactored dashboard API endpoints
- Improved meeting template system

### Fixed
- Auth guard improvements
- TTS pipeline reliability
- Startup deduplication
- AdClaw integration stability

## [0.6.0] - 2026-04-15

### Added
- Voice cloning and transcript generation
- Slack integration
- GitHub Action workflow
- Stripe billing scaffold
- pytest suite

## [0.5.0] - 2026-04-10

### Added
- Voice overrides
- Meeting templates
- Cost ledger
- Fly.io deployment support

## [0.4.0] - 2026-04-05

### Added
- Server-Sent Events (SSE)
- NERVIX card integration
- Paperclip adapter
- Theater mode

## [0.3.0] - 2026-03-28

### Added
- Data ingestion pipeline
- Multi-tenant support
- Webhooks
- Metrics endpoint
- Share links
- CI/CD pipeline

## [0.2.0] - 2026-03-20

### Added
- Professional README
- Architecture documentation
- API reference
- Embeddable agent interface

## [0.1.0] - 2026-03-15

### Added
- Initial SemeClaw release
- War Room dashboard
- Basic agent orchestration
- Paperclip bridge
