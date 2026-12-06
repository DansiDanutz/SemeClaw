# SemeClaw improvement goal — release integrity, architecture, hardening

A persistent, resumable goal for any agent (Claude Code, Codex, Cursor) or human
working on SemeClaw. Derived from the 2026-08-26 senior engineering review
(13 findings, SC-01…SC-13). Work through it top to bottom; each phase makes the
next one easier. Update the status column as items land — this file is the
single source of truth for what remains.

**Operating rules**

- Follow `AGENTS.md` and the conventions in `CLAUDE.md`.
- Every change ships with tests where testable and a `CHANGELOG.md` entry under
  `## [Unreleased]` (versions are assigned by the release pipeline, not PRs —
  see `VERSIONING.md`).
- Never point `cloudflare/pages/manifest.json` at unpublished artifacts — the
  manifest advertises only releases whose tag and Docker image already exist.
- Never commit runtime data (`audit/`, `configured-secret/`, `data/`).
- Prefer the smallest reversible change; one concern per PR where possible.

---

## Phase 0 — unblock (owner actions, minutes)

| # | Item | Finding | Status |
|---|------|---------|--------|
| 0.1 | Disable the `daily-release` workflow for one cycle (Actions tab), merge PR #41, re-enable | SC-02, SC-04 | ⬜ owner |
| 0.2 | Greptile: owner decided not to pay. `greptile.json` removed from the repo (PR #44); it was never a branch-protection required check. Remaining owner step: uninstall the Greptile GitHub App (github.com → Settings → Applications → Greptile → Uninstall) to stop the per-push trial notices | SC-08 | 🟡 config removed; app uninstall = owner |

## Phase 1 — release integrity (done in PR #41)

| # | Item | Finding | Status |
|---|------|---------|--------|
| 1.1 | Upgrade `cryptography` → 50.0.0, `h2` → 4.4.1 (CVE fixes) | SC-04 | ✅ PR #41 |
| 1.2 | Repair stuck manifest `version` field; pattern-based workflow sed | SC-03 | ✅ PR #41 |
| 1.3 | Order manifest publication after Docker image push | SC-03 | ✅ PR #41 |
| 1.4 | Gate the daily release on lint + full test suite (`test` job) | SC-01 | ✅ PR #41 |
| 1.5 | Skip the daily release when nothing substantive changed since the last tag | SC-02 | ✅ PR #41 |
| 1.6 | Compute the release ZIP's sha256 and publish it in the manifest | SC-03 | ✅ PR #41 |
| 1.7 | Fix boot-crash `logger` use in `server.py` AdClaw fallback (F821) | SC-05/09 | ✅ PR #41 |
| 1.8 | Fix `NameError` broadcast in meeting user-comment route (F821) | SC-05/09 | ✅ PR #41 |
| 1.9 | Re-enable `F821` globally; scope fixture exemption to test dirs | SC-09 | ✅ PR #41 |
| 1.10 | Move `pytest`/`pytest-asyncio` from runtime deps to the dev group | SC-06 | ✅ PR #41 |
| 1.11 | Stop tests hijacking `os.environ.get` globally (CWD data-dir leak) | SC-07 | ✅ PR #41 |
| 1.12 | `.gitignore` backstops for `audit/` and `configured-secret/`; delete `ad-semeclaw.bak.*` | SC-07/10 | ✅ PR #41 |

## Phase 2 — kill the version race (next 2 weeks)

| # | Item | Finding | Status |
|---|------|---------|--------|
| 2.1 | Centralize version assignment in the release pipeline: PRs stop bumping versions; the daily pipeline (test-gated, skip-if-unchanged) mints versions, promotes `[Unreleased]` changelog sections, and refreshes the badge | SC-02 | ✅ PR #41 |
| 2.2 | Delete `scripts/check_version_bumped.sh` PR gate; PR template asks for an `[Unreleased]` changelog entry instead | SC-02 | ✅ PR #41 |
| 2.3 | Release-time smoke test: after deploying, fetch the live manifest from the Pages deployment URL and assert `version` equals the new release and `sha256` is non-empty (this failure mode went unnoticed for months) | SC-03 | ✅ PR #41 |
| 2.4 | Consider cosign signatures for the GHCR image | SC-03 | ⬜ |

## Phase 3 — architecture (next month, incremental)

| # | Item | Finding | Status |
|---|------|---------|--------|
| 3.1 | Extract `APIRouter` modules from `server.py` by surface, one PR each, until it is app assembly + middleware only. Done: **voice** (tts/stt/voices → `routes/voice.py`, −550 lines, dead edge-tts era code dropped), **reports** (5 routes → `routes/reports.py`), **dead MOVED bodies** (`api_agent_manifest`/`api_board`, −200 lines), **fleet** (run tracking/health/history/droplet probes → `routes/fleet.py`), **meeting media** (script/audio/list/pin → `routes/meeting_media.py`), **meeting Q&A** (redirect/replan/finalize → `routes/meeting_qa.py`), **live meeting** (inject/say/ai-respond/chat history → `routes/meeting_live.py`), **task meetings** (live engine + script generation + history/answer/comment → `routes/task_meetings.py`, dashboard Task Meeting restored on its own start path), **paperclip** (agent-card/trigger/agents → `routes/paperclip.py`), **webhooks/SSE/share** (→ `routes/webhooks.py`), **DLQ admin** (→ `routes/dlq_admin.py`), **meeting templates** (→ `routes/meeting_templates.py`), **transcripts/replay** (→ `routes/transcripts.py`), **execute/builds** (→ `routes/builds.py`), **skill registry** (→ `routes/skills.py`), **Telegram alerts** (→ `routes/alerts.py`), **pipeline runs** (→ `routes/runs.py`), **tenant costs** (→ `routes/billing.py`), **ad slides/spotlight** (→ `routes/ad_slides.py`), **pages/state** (→ `routes/pages.py`). Done: every HTTP route lives in `routes/`; server.py (1,663 lines, from 6,096) is app assembly, middleware, shared helpers and the `/ws` WebSocket | SC-05 | ✅ done |
| 3.2 | Deduplicate module config: the top-of-module block is now the single normalized source for `SEMECLAW_API_KEY` / `CORS_ORIGINS` / `FRAME_ANCESTORS` / `TENANT_ID` / `PUBLIC_URL`; the shadowing second read is gone | SC-05 | ✅ PR #41 |
| 3.3 | Split `index.html` (5,475 lines) into static JS/CSS files | SC-05 | ⬜ |
| 3.4 | Dependency slimming: extras for `semeclaw[voice]` (kokoro, faster-whisper, onnxruntime, soundfile), `[media]` (yt-dlp), `[aws]` (boto3); port `competitor_dashboard.py` off Flask so `flask`/`flask-cors` drop from the default install; re-run `pip-audit` on the slimmed set | SC-06 | ⬜ |
| 3.5 | Decide the mono-repo question: `apps/` + `packages/` with per-package versioning, or extract `adclaw`/`nervix_platform`/`sentinel`/`coordinator`/`kpis`/`website` — deliberate either way | SC-10 | ⬜ |
| 3.6 | Relocate `Bat/` Windows helpers into `scripts/windows/` (owner sign-off — they may be pinned shortcuts) | SC-10 | ⬜ |

## Phase 4 — hardening for embedders (before the next NERVIX/Paperclip push)

| # | Item | Finding | Status |
|---|------|---------|--------|
| 4.1 | Per-IP rate limits on expensive open endpoints — **review correction:** a dependency-free sliding-window limiter already exists in `server.py` covering `/api/tts` (60/min), `/api/stt`, meeting audio/script, spotlight clicks. Residual: make limits env-tunable and consider covering cheap read surfaces | SC-11 | 🟡 mostly pre-existing |
| 4.2 | Audit open read endpoints for tenant-scoped data; require tenant tokens where found | SC-11 | ⬜ |
| 4.3 | Enforce minimum JWT signing-secret length (≥32 bytes) at startup, fail closed like `SEMECLAW_API_KEY`; fix short keys in tests (owner sign-off — verify prod key length first so boot doesn't break) | SC-12 | ⬜ |
| 4.4 | `pytest --cov` in CI with a ratcheting floor — measured 55%, floor set at 54 (`--cov-fail-under=54`); raise the floor whenever coverage rises, never lower it | SC-13 | ✅ PR #41 |
| 4.5 | Error tracking (Sentry or self-hosted GlitchTip) wired into the FastAPI app | SC-13 | ⬜ |
| 4.6 | OpenAPI contract tests asserting `INTEGRATION.md`'s public surface never breaks | SC-11 | ⬜ |
| 4.7 | Ratchet mypy module-by-module, starting with `war_room/v1/` (billing deserves types) | SC-09 | ⬜ |

## Completion criteria

- No release ships untested; no release ships with zero changes.
- The update manifest always advertises the newest published release with a
  verifiable checksum, and CI proves it.
- PRs never race the release bot for version numbers.
- `server.py` under 1,000 lines; default install auditable by an embedder.
- Open endpoints rate-limited; coverage floor and error tracking in place.

**Reference:** full review with evidence → session artifact "SemeClaw Engineering
Review" (2026-08-26); findings SC-01…SC-13 map to the tables above.
