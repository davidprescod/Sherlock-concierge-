"""Pre-flight PII filter and Sherlock Lens portfolio redirect guard."""

import re
from dataclasses import dataclass, field
from typing import List

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# Matches UK mobile/landline & common international phone formats (10+ digits)
PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?44\s?7\d{3}|\(?0\d{2,4}\)?|\+\d{1,3})[\s.-]?\d{3,4}[\s.-]?\d{3,4}(?!\w)"
)
NINO_RE = re.compile(
    r"\b[A-Z]{2}\s?\d{2}\s?\d{2}\s?\d{2}\s?[A-D]\b", re.IGNORECASE
)
DOB_RE = re.compile(
    r"\b(?:DOB|Date of Birth)\s*[:\-]?\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b",
    re.IGNORECASE,
)

PORTFOLIO_KEYWORDS = (
    "learner portfolio",
    "full portfolio",
    "witness testimony",
    "observation record",
    "reflective account",
    "candidate declaration",
    "unredacted",
)


@dataclass
class PreflightResult:
    sanitized_text: str
    redactions: List[str] = field(default_factory=list)
    blocked: bool = False
    block_reason: str = ""
    redirect_module: str = ""


def strip_pii(text: str) -> PreflightResult:
    """Strip common PII (emails, phone numbers, NINOs, explicit DOBs) from text."""
    redactions: List[str] = []
    cleaned = text

    if EMAIL_RE.search(cleaned):
        cleaned = EMAIL_RE.sub("[REDACTED_EMAIL]", cleaned)
        redactions.append("email")

    if PHONE_RE.search(cleaned):
        cleaned = PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
        redactions.append("phone")

    if NINO_RE.search(cleaned):
        cleaned = NINO_RE.sub("[REDACTED_NINO]", cleaned)
        redactions.append("nino")

    if DOB_RE.search(cleaned):
        cleaned = DOB_RE.sub("[REDACTED_DOB]", cleaned)
        redactions.append("dob")

    return PreflightResult(sanitized_text=cleaned, redactions=redactions)


def preflight_brief_check(
    brief_text: str, max_chars: int = 4500
) -> PreflightResult:
    """Run pre-flight PII stripping and oversized/portfolio guard before audit_brief."""
    stripped = strip_pii(brief_text or "")
    text_len = len(stripped.sanitized_text.strip())
    lower = stripped.sanitized_text.lower()

    if text_len > max_chars:
        return PreflightResult(
            sanitized_text="",
            redactions=stripped.redactions,
            blocked=True,
            block_reason="OVERSIZED_DOCUMENT",
            redirect_module="LENS",
        )

    if text_len > 1200 and any(kw in lower for kw in PORTFOLIO_KEYWORDS):
        return PreflightResult(
            sanitized_text="",
            redactions=stripped.redactions,
            blocked=True,
            block_reason="PORTFOLIO_UPLOAD_BLOCKED",
            redirect_module="LENS",
        )

    return stripped


def is_portfolio_upload_request(user_message: str, max_chars: int = 4500) -> bool:
    """Detect if a mobile chat message is attempting to paste/upload a full learner portfolio."""
    if not user_message:
        return False
    if len(user_message.strip()) > max_chars:
        return True
    lower = user_message.lower()
    portfolio_phrases = (
        "upload portfolio",
        "here is the learner's portfolio",
        "here is the full portfolio",
        "paste the portfolio",
        "check this learner portfolio",
        "assess this portfolio",
        "grade this portfolio",
    )
    return any(phrase in lower for phrase in portfolio_phrases)


def sanitize_learner_code(code: str) -> str:
    """Ensure learner_code contains only safe anonymous code characters."""
    if not code:
        return "ANON"
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", code.strip().upper())
    return cleaned[:16] or "ANON"
