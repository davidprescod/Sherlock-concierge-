"""Tool declarations (Gemini function calling) and clean stub/adapter handlers."""

import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Protocol

from .audit_log import MetadataAuditLogger
from .config import OrchestratorConfig
from .pii_filter import preflight_brief_check, sanitize_learner_code

LIVE_ENVIRONMENTS = (
    "WORKSHOP_BAY",
    "STUDIO_STAGE",
    "TRAINING_KITCHEN",
    "SIMULATED_CARE_LAB",
    "TRAINING_SALON",
    "OTHER_CONTROLLED",
)

SESSION_FILTERS = (
    "PENDING_LINKS",
    "READY_FOR_SIGNOFF",
    "GAPS_FLAGGED",
    "ALL_TODAY",
)

TARGET_MODULES = ("BRIEF", "VIVA", "VOICE", "VOICE_LIVE", "LENS")

COMPLIANCE_TOPICS = (
    "DPIA_GDPR",
    "OFQUAL_JCQ",
    "COMMAND_VERBS",
    "PRICING_PLANS",
    "SUITE_ROUTING",
)

# Gemini Interactions / Function Calling tool declarations
TOOL_DECLARATIONS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "name": "audit_brief",
        "description": (
            "Runs a Sherlock Brief pre-delivery audit: checks criteria suitability, "
            "command-verb alignment across UK vocational qualifications, LLM-cheat risk, "
            "and generates 5 spoken verification questions."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "brief_text": {
                    "type": "string",
                    "description": "The assessment brief or task prompt text to audit (no learner PII).",
                },
                "qualification_level": {
                    "type": "string",
                    "description": "Optional UK qualification level (e.g. Level 2 NVQ, Level 3 BTEC, Level 4 Apprenticeship, EPA).",
                },
                "target_verbs": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of target command verbs (e.g. describe, explain, evaluate, justify).",
                },
            },
            "required": ["brief_text"],
        },
    },
    {
        "type": "function",
        "name": "create_viva_link",
        "description": (
            "Generates a time-limited, zero-PII 5-question Sherlock Viva audio link ready to forward to a learner."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "unit_ref": {
                    "type": "string",
                    "description": "Qualification unit reference (e.g. UNIT-302, KSB-K4).",
                },
                "learner_code": {
                    "type": "string",
                    "description": "Anonymous learner session code or initials (never full name or DOB).",
                },
                "expiry_hours": {
                    "type": "integer",
                    "description": "Link expiry window in hours (default 48, max 168).",
                },
                "custom_questions": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional custom Viva questions (up to 5).",
                },
            },
            "required": ["unit_ref", "learner_code"],
        },
    },
    {
        "type": "function",
        "name": "create_live_link",
        "description": (
            "Generates a Sherlock Voice Live link for controlled practical environments, "
            "enforcing a mandatory 10-second Clear Room check before the camera opens."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "unit_ref": {
                    "type": "string",
                    "description": "Practical unit or observation reference.",
                },
                "learner_code": {
                    "type": "string",
                    "description": "Anonymous learner session code or initials.",
                },
                "environment_type": {
                    "type": "string",
                    "enum": list(LIVE_ENVIRONMENTS),
                    "description": "Controlled practical environment type.",
                },
                "max_duration_minutes": {
                    "type": "integer",
                    "description": "Maximum live session duration in minutes (default 20, max 60).",
                },
            },
            "required": ["unit_ref", "learner_code", "environment_type"],
        },
    },
    {
        "type": "function",
        "name": "get_session_status",
        "description": (
            "Returns zero-PII coverage summaries and gap counts for active assessment sessions."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "filter": {
                    "type": "string",
                    "enum": list(SESSION_FILTERS),
                    "description": "Status filter for sessions.",
                },
                "learner_code": {
                    "type": "string",
                    "description": "Optional anonymous learner code to filter by.",
                },
            },
            "required": ["filter"],
        },
    },
    {
        "type": "function",
        "name": "get_desktop_handoff_link",
        "description": (
            "Returns an authenticated deep link straight to the Desktop Workbench sign-off or module screen."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "target_module": {
                    "type": "string",
                    "enum": list(TARGET_MODULES),
                    "description": "Target Sherlock suite module on Desktop Workbench.",
                },
                "session_id": {
                    "type": "string",
                    "description": "Optional anonymous session ID to open directly.",
                },
            },
            "required": ["target_module"],
        },
    },
    {
        "type": "function",
        "name": "answer_compliance_qa",
        "description": (
            "Answers UK vocational compliance, DPIA/GDPR, Ofqual/JCQ, command-verb, pricing, or suite routing questions."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "enum": list(COMPLIANCE_TOPICS),
                    "description": "Compliance or suite topic category.",
                },
                "question": {
                    "type": "string",
                    "description": "The user's specific compliance or workflow question.",
                },
            },
            "required": ["topic", "question"],
        },
    },
]


class SherlockBackendProtocol(Protocol):
    """Clean interface for plugging in production Sherlock backend endpoints."""

    def audit_brief(self, args: Dict[str, Any]) -> Dict[str, Any]: ...
    def create_viva_link(self, args: Dict[str, Any]) -> Dict[str, Any]: ...
    def create_live_link(self, args: Dict[str, Any]) -> Dict[str, Any]: ...
    def get_session_status(self, args: Dict[str, Any]) -> Dict[str, Any]: ...
    def get_desktop_handoff_link(self, args: Dict[str, Any]) -> Dict[str, Any]: ...
    def answer_compliance_qa(self, args: Dict[str, Any]) -> Dict[str, Any]: ...


class SherlockStubBackend:
    """Default stub/mock backend with realistic UK vocational assessment responses."""

    def __init__(self, config: OrchestratorConfig) -> None:
        self.config = config

    def audit_brief(self, args: Dict[str, Any]) -> Dict[str, Any]:
        raw_text = str(args.get("brief_text", ""))
        qual_level = str(args.get("qualification_level") or "Level 3 Vocational")
        target_verbs = args.get("target_verbs") or ["explain", "evaluate", "justify"]

        preflight = preflight_brief_check(raw_text, max_chars=self.config.max_brief_chars)
        if preflight.blocked:
            handoff = self.get_desktop_handoff_link({"target_module": "LENS"})
            return {
                "status": "LENS_REDIRECT",
                "alert": True,
                "reason": preflight.block_reason,
                "message": (
                    "Full learner portfolios or oversized documents cannot be processed in mobile chat. "
                    "Use Sherlock Lens on the Desktop Workbench so local PII redaction runs first."
                ),
                "desktop_handoff_url": handoff["url"],
            }

        text = preflight.sanitized_text.strip()
        lower = text.lower()
        detected_verbs = [
            v
            for v in ("identify", "list", "describe", "explain", "analyse", "analyze", "evaluate", "justify", "demonstrate")
            if v in lower
        ]
        missing_verbs = [v for v in target_verbs if v.lower() not in lower]

        # Heuristic LLM-cheat risk: generic essay prompts without workplace specificity
        generic_signals = sum(
            1
            for phrase in ("write an essay", "discuss the importance", "in your own words", "research online")
            if phrase in lower
        )
        workplace_signals = sum(
            1
            for phrase in ("your workplace", "site", "log", "supervisor", "risk assessment", "client", "bay", "shift")
            if phrase in lower
        )
        if generic_signals > 0 and workplace_signals == 0:
            cheat_risk = "HIGH"
        elif workplace_signals >= 2:
            cheat_risk = "LOW"
        else:
            cheat_risk = "MEDIUM"

        brief_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()[:8].upper()
        questions = [
            f"Walk me through the exact steps you took on your last shift for this {qual_level} task.",
            "Which regulation or workplace standard did you apply, and what would happen if you skipped it?",
            "Describe one unexpected issue you hit during the task and how you resolved it.",
            "Why did you choose that method or tool over an alternative?",
            "If an IQA asked for primary evidence of this decision tomorrow, what could you show on site?",
        ]

        return {
            "status": "AUDIT_COMPLETE",
            "alert": False,
            "audit_id": f"BRF-{brief_hash}",
            "qualification_level": qual_level,
            "pii_redactions_applied": preflight.redactions,
            "criteria_suitability": "SUITABLE_WITH_EDITS" if missing_verbs or cheat_risk != "LOW" else "SUITABLE",
            "command_verb_alignment": {
                "target_verbs": target_verbs,
                "detected_verbs": detected_verbs,
                "missing_verbs": missing_verbs,
            },
            "llm_cheat_risk": cheat_risk,
            "verification_questions": questions,
            "human_in_the_loop_note": "Adviser check only — final brief approval stays with the assessor/IQA on Desktop.",
        }

    def create_viva_link(self, args: Dict[str, Any]) -> Dict[str, Any]:
        unit_ref = str(args.get("unit_ref", "UNIT-000")).strip().upper()
        learner_code = sanitize_learner_code(str(args.get("learner_code", "ANON")))
        expiry_hours = min(max(int(args.get("expiry_hours") or 48), 1), 168)
        custom_questions = args.get("custom_questions") or []
        token = secrets.token_urlsafe(8)
        expires_at = (
            datetime.now(timezone.utc) + timedelta(hours=expiry_hours)
        ).isoformat()

        return {
            "status": "VIVA_LINK_CREATED",
            "alert": False,
            "session_id": f"VIVA-{token[:6].upper()}",
            "unit_ref": unit_ref,
            "learner_code": learner_code,
            "question_count": 5,
            "custom_questions_included": min(len(custom_questions), 5),
            "zero_pii_enforced": True,
            "expires_at": expires_at,
            "expiry_hours": expiry_hours,
            "share_url": f"{self.config.desktop_base_url}/viva/s/{token}",
        }

    def create_live_link(self, args: Dict[str, Any]) -> Dict[str, Any]:
        unit_ref = str(args.get("unit_ref", "PRAC-000")).strip().upper()
        learner_code = sanitize_learner_code(str(args.get("learner_code", "ANON")))
        env_type = str(args.get("environment_type", "OTHER_CONTROLLED")).upper()
        if env_type not in LIVE_ENVIRONMENTS:
            env_type = "OTHER_CONTROLLED"
        max_mins = min(max(int(args.get("max_duration_minutes") or 20), 5), 60)
        token = secrets.token_urlsafe(8)

        return {
            "status": "LIVE_LINK_CREATED",
            "alert": False,
            "session_id": f"LIVE-{token[:6].upper()}",
            "unit_ref": unit_ref,
            "learner_code": learner_code,
            "environment_type": env_type,
            "max_duration_minutes": max_mins,
            "clear_room_check_seconds": 10,
            "clear_room_check_mandatory": True,
            "share_url": f"{self.config.desktop_base_url}/live/s/{token}",
            "gate_notice": "Camera remains locked until the mandatory 10-second Clear Room check passes.",
        }

    def get_session_status(self, args: Dict[str, Any]) -> Dict[str, Any]:
        flt = str(args.get("filter", "ALL_TODAY")).upper()
        if flt not in SESSION_FILTERS:
            flt = "ALL_TODAY"
        learner_filter = args.get("learner_code")
        sanitized_code = (
            sanitize_learner_code(str(learner_filter)) if learner_filter else None
        )

        sessions = [
            {
                "session_id": "VIVA-91A2",
                "module": "VIVA",
                "learner_code": "LRN-402",
                "unit_ref": "ENG-304",
                "status": "GAPS_FLAGGED",
                "coverage_pct": 80,
                "gap_count": 1,
                "summary": "4/5 criteria evidenced; K4 fault-isolation justification needs follow-up.",
            },
            {
                "session_id": "LIVE-77B8",
                "module": "VOICE_LIVE",
                "learner_code": "LRN-118",
                "unit_ref": "CARE-201",
                "status": "READY_FOR_SIGNOFF",
                "coverage_pct": 100,
                "gap_count": 0,
                "summary": "Clear Room check passed; all 5 practical criteria observed. Ready for assessor sign-off.",
            },
            {
                "session_id": "VIVA-33C4",
                "module": "VIVA",
                "learner_code": "LRN-509",
                "unit_ref": "HOSP-302",
                "status": "PENDING_LINKS",
                "coverage_pct": 0,
                "gap_count": 0,
                "summary": "Viva link dispatched; awaiting learner audio response (expires in 36h).",
            },
        ]

        if sanitized_code:
            sessions = [s for s in sessions if s["learner_code"] == sanitized_code]
        if flt != "ALL_TODAY":
            sessions = [s for s in sessions if s["status"] == flt]

        has_alert = any(
            s["status"] in ("GAPS_FLAGGED", "READY_FOR_SIGNOFF") for s in sessions
        )
        total_gaps = sum(s["gap_count"] for s in sessions)

        return {
            "status": flt,
            "alert": has_alert,
            "session_count": len(sessions),
            "total_gaps": total_gaps,
            "sessions": sessions,
            "human_in_the_loop_note": "Review and final sign-off must be completed by the human assessor on Desktop Workbench.",
        }

    def get_desktop_handoff_link(self, args: Dict[str, Any]) -> Dict[str, Any]:
        module = str(args.get("target_module", "VIVA")).upper()
        if module not in TARGET_MODULES:
            module = "VIVA"
        session_id = str(args.get("session_id") or "").strip().upper()
        handoff_token = secrets.token_urlsafe(10)
        slug = module.lower().replace("_", "-")
        path = f"/workbench/{slug}"
        if session_id:
            path += f"/signoff/{session_id}"
        else:
            path += "/queue"

        return {
            "status": "HANDOFF_READY",
            "alert": False,
            "target_module": module,
            "session_id": session_id or None,
            "url": f"{self.config.desktop_base_url}{path}?handoff={handoff_token}",
            "note": "Authenticated deep link to Desktop Workbench for human assessor sign-off.",
        }

    def answer_compliance_qa(self, args: Dict[str, Any]) -> Dict[str, Any]:
        topic = str(args.get("topic", "SUITE_ROUTING")).upper()
        if topic not in COMPLIANCE_TOPICS:
            topic = "SUITE_ROUTING"
        question = str(args.get("question", ""))

        kb = {
            "DPIA_GDPR": (
                "Sherlock mobile concierge stores zero learner PII and zero raw transcripts. "
                "Paid-tier Gemini calls use non-training endpoints (`SHERLOCK_PROD_KEY`). "
                "Full learner portfolios must go through Sherlock Lens on desktop so local PII redaction runs before cloud analysis."
            ),
            "OFQUAL_JCQ": (
                "Sherlock never grades, passes, fails, or signs off competence. "
                "All AI outputs are advisory evidence aids; final assessment judgement and IQA sign-off remain strictly with the qualified human assessor on Desktop Workbench."
            ),
            "COMMAND_VERBS": (
                "Sherlock Brief checks task prompts against UK vocational command verbs "
                "(e.g., Level 2 'describe/identify' vs Level 3+ 'explain/analyse/evaluate/justify') and flags under-pitched tasks before delivery."
            ),
            "PRICING_PLANS": (
                "Orchestration runs on `gemini-3.5-flash-lite` ($0.30 / $2.50 per 1M input/output tokens). "
                "Paid tier (`SHERLOCK_PROD_KEY`) uses non-training API terms; trial accounts use `SHERLOCK_TRIAL_KEY`."
            ),
            "SUITE_ROUTING": (
                "Use Brief to audit task prompts pre-delivery, Viva for 5-question async audio checks, "
                "Voice for recorded assessor-learner discussions, Voice Live for controlled practical bays (with 10s Clear Room check), "
                "and Lens on Desktop for full written portfolios."
            ),
        }

        return {
            "status": "COMPLIANCE_ANSWERED",
            "alert": False,
            "topic": topic,
            "question_received": question[:160],
            "guidance": kb[topic],
        }


class ToolRouter:
    """Executes tool calls, enforces metadata-only logging, and tracks alert states."""

    def __init__(
        self,
        backend: SherlockBackendProtocol,
        audit_logger: MetadataAuditLogger,
    ) -> None:
        self.backend = backend
        self.audit_logger = audit_logger
        self._handlers: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {
            "audit_brief": self.backend.audit_brief,
            "create_viva_link": self.backend.create_viva_link,
            "create_live_link": self.backend.create_live_link,
            "get_session_status": self.backend.get_session_status,
            "get_desktop_handoff_link": self.backend.get_desktop_handoff_link,
            "answer_compliance_qa": self.backend.answer_compliance_qa,
        }

    def execute(self, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        handler = self._handlers.get(tool_name)
        if handler is None:
            result = {
                "status": "UNKNOWN_TOOL",
                "alert": False,
                "error": f"Unknown tool: {tool_name}",
            }
            self.audit_logger.log_event(tool_name, "UNKNOWN_TOOL", "N/A")
            return result

        result = handler(args or {})
        learner_code = str(
            (args or {}).get("learner_code")
            or result.get("learner_code")
            or "N/A"
        )
        self.audit_logger.log_event(
            tool_name=tool_name,
            status=str(result.get("status", "OK")),
            learner_code=learner_code,
        )
        return result
