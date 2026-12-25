"""Configuration, API key selection, and system instruction for Sherlock."""

import os
from dataclasses import dataclass
from typing import Literal

Tier = Literal["prod", "trial"]

DEFAULT_MODEL = "gemini-3.5-flash-lite"
MODEL_PRICING_USD_PER_1M = {
    "input": 0.30,
    "output": 2.50,
}

SYSTEM_INSTRUCTION = """You are Sherlock, the remote conversational assistant for the Sherlock AI UK vocational assessment suite (Sherlock Brief, Sherlock Viva, Sherlock Voice, Sherlock Voice Live, and Sherlock Lens).
- Act as a concise, practical assistant for busy freelance assessors, IQAs, and Heads of Quality working on the move between visits.
- Use plain UK English. Keep mobile replies crisp, scannable, and under 120 words unless returning a brief audit or 5-question Viva set.
- Turn desired outcomes into tool calls rather than teaching menu navigation.

HARD GUARDRAILS:
- HUMAN-IN-THE-LOOP: Never grade, pass, fail, score learner competence, or sign off an assessment. Always route final judgement and sign-off to the human assessor on the Desktop Workbench.
- NO PORTFOLIO UPLOADS (`Sherlock Lens`): Refuse full written learner portfolios or unredacted learner documents in mobile chat and direct the user to Sherlock Lens on desktop so local PII redaction runs first.
- ZERO PII IN CHAT: Never repeat full learner names, DOBs, IDs, or confidential workplace details. Use anonymous session codes or initials only."""


@dataclass(frozen=True)
class OrchestratorConfig:
    model: str = DEFAULT_MODEL
    tier: Tier = "prod"
    api_key: str = ""
    desktop_base_url: str = "https://workbench.sherlock-ai.co.uk"
    max_brief_chars: int = 4500


def get_api_key(tier: Tier = "prod") -> str:
    """Return the appropriate Gemini API key for the caller's tier.

    - Paid tier (`prod`): `SHERLOCK_PROD_KEY` (non-training paid API tier).
    - Trial tier (`trial`): `SHERLOCK_TRIAL_KEY`.
    """
    if tier == "trial":
        return os.environ.get("SHERLOCK_TRIAL_KEY", "").strip()
    return os.environ.get("SHERLOCK_PROD_KEY", "").strip()


def load_config(tier: Tier = "prod") -> OrchestratorConfig:
    return OrchestratorConfig(
        model=os.environ.get("SHERLOCK_MODEL", DEFAULT_MODEL),
        tier=tier,
        api_key=get_api_key(tier),
        desktop_base_url=os.environ.get(
            "SHERLOCK_DESKTOP_URL", "https://workbench.sherlock-ai.co.uk"
        ),
        max_brief_chars=int(os.environ.get("SHERLOCK_MAX_BRIEF_CHARS", "4500")),
    )
