# Sherlock — Mobile-First Assessment Concierge PWA

Remote conversational concierge and orchestrator for the **Sherlock AI UK vocational assessment suite** (Brief, Viva, Voice, Voice Live, and Lens).

## Features
- **Mobile-first installable PWA** (`public/manifest.webmanifest`, `public/sw.js`) with single-thread chat, hold-to-speak voice input, and one-tap shortcut chips (`Audit Brief`, `Send Viva Link`, `Check Gaps`, `Desktop Sign-off`).
- **Animated `<sherlock-avatar>` component** (`public/js/sherlock-avatar.js`) supporting `greeting`, `idle`, `listening`, `thinking`, and `alert` states, `.webm` -> `.webp` -> `.png` asset fallback, fixed aspect-ratio containers, and `prefers-reduced-motion: reduce`.
- **Gemini `gemini-3.5-flash-lite` function calling** (`sherlock/orchestrator.py`) using `SHERLOCK_PROD_KEY` (paid, non-training) or `SHERLOCK_TRIAL_KEY` (trial), with a deterministic local fallback when no key is set.
- **Zero-PII & Human-in-the-Loop guardrails** (`sherlock/pii_filter.py`, `sherlock/audit_log.py`): pre-flight PII stripping, oversized/portfolio redirect to Desktop `Sherlock Lens`, and metadata-only audit logging (`timestamp`, `tool_name`, `learner_code`, `status`).

## Quick Start
```bash
export SHERLOCK_PROD_KEY="your-paid-tier-key"
python3 server.py
```
Open `http://localhost:8080` on mobile or desktop.

## Tests
```bash
python3 -m unittest discover -s tests -v
```
