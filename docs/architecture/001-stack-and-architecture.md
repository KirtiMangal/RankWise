# ADR-001: RankWise Stack & Architecture

- **Status:** Accepted (MVP)
- **Date:** 2026-12-17

## Context
RankWise requires strict server-side authorization (role, institution, and recruiter opportunity assignment), deterministic explainable eligibility evaluation, transactional application submission with snapshots and idempotency, RFC 9457 `application/problem+json` error responses, and accessible (WCAG 2.2 AA) workflows for four personas.

## Decision
1. **Backend:** Python 3.13 + FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Alembic.
   - Supports SQLite for zero-friction local development/testing and PostgreSQL for staging/production via `DATABASE_URL`.
   - Domain rules (`eligibility`, `stages`, `redaction`, `analytics`) live in pure `app/domain/` modules separate from FastAPI routers.
2. **Frontend:** React + TypeScript + Vite + Tailwind CSS v4.
   - Typed `/api/v1` client handling `application/problem+json`, `ETag`/`If-Match`, and `Idempotency-Key`.
3. **Adapters:** Storage (`LocalPrivateStorage`), Email (`ConsoleEmailAdapter`), AI (`NullAIAdapter` / `HeuristicAIAdapter`), and SSO (`SSOProvider` boundary) are hidden behind interfaces so production providers can replace local defaults without changing domain logic.
4. **Unresolved Institutional Policies:** Stored per institution in `Institution.policy_config` (e.g., `allow_needs_review_apply`, `withdrawal_allowed_statuses`, `recruiter_visible_fields`, `confirmed_placement_statuses`, `acknowledgement_version`) rather than hardcoded.
