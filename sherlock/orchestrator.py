"""Sherlock conversational orchestrator using gemini-3.5-flash-lite with function calling."""

import json
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from .audit_log import MetadataAuditLogger
from .config import OrchestratorConfig, SYSTEM_INSTRUCTION
from .pii_filter import is_portfolio_upload_request, strip_pii
from .tools import TOOL_DECLARATIONS, ToolRouter


def _to_gemini_function_declarations() -> List[Dict[str, Any]]:
    return [
        {
            "name": decl["name"],
            "description": decl["description"],
            "parameters": decl["parameters"],
        }
        for decl in TOOL_DECLARATIONS
    ]


class SherlockOrchestrator:
    def __init__(
        self,
        config: OrchestratorConfig,
        router: ToolRouter,
        audit_logger: MetadataAuditLogger,
    ) -> None:
        self.config = config
        self.router = router
        self.audit_logger = audit_logger

    def handle_message(
        self,
        user_message: str,
        history: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        """Process one user turn with pre-flight PII/Lens guardrails and tool calling."""
        # 1. Pre-flight portfolio / oversized paste guardrail
        if is_portfolio_upload_request(user_message, self.config.max_brief_chars):
            handoff = self.router.execute(
                "get_desktop_handoff_link", {"target_module": "LENS"}
            )
            self.audit_logger.log_event("lens_guard", "LENS_REDIRECT", "N/A")
            return {
                "reply": (
                    "Full learner portfolios or long documents cannot be uploaded in mobile chat. "
                    "Please open **Sherlock Lens** on the Desktop Workbench so local PII redaction runs first.\n\n"
                    f"Desktop link: {handoff['url']}"
                ),
                "tool_calls": [
                    {
                        "name": "get_desktop_handoff_link",
                        "result": handoff,
                    }
                ],
                "avatar_state": "alert",
                "model": self.config.model,
                "tier": self.config.tier,
                "mode": "guardrail",
            }

        # 2. Strip any incidental PII before sending to model or tools
        cleaned = strip_pii(user_message)
        safe_message = cleaned.sanitized_text

        # 3. Call Gemini 3.5 Flash-Lite if an API key is configured
        if self.config.api_key:
            try:
                return self._run_gemini_turn(safe_message, history or [])
            except Exception as exc:
                # Fall back gracefully to local router if network/key fails
                fallback = self._run_local_router(safe_message)
                fallback["api_fallback_reason"] = type(exc).__name__
                return fallback

        # 4. Local deterministic orchestrator when running without an API key
        return self._run_local_router(safe_message)

    def _run_gemini_turn(
        self, safe_message: str, history: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        contents: List[Dict[str, Any]] = []
        for turn in history[-6:]:
            role = "model" if turn.get("role") == "assistant" else "user"
            text = strip_pii(str(turn.get("content", ""))).sanitized_text
            if text:
                contents.append({"role": role, "parts": [{"text": text}]})
        contents.append({"role": "user", "parts": [{"text": safe_message}]})

        executed_tools: List[Dict[str, Any]] = []
        alert_triggered = False
        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.config.model}:generateContent?key={self.config.api_key}"
        )

        for _ in range(3):
            payload = {
                "system_instruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
                "contents": contents,
                "tools": [{"function_declarations": _to_gemini_function_declarations()}],
                "generation_config": {"temperature": 0.2, "max_output_tokens": 512},
            }
            req = urllib.request.Request(
                endpoint,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            candidates = data.get("candidates") or []
            if not candidates:
                break
            model_content = candidates[0].get("content") or {}
            parts = model_content.get("parts") or []
            contents.append({"role": "model", "parts": parts})

            fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not fn_calls:
                text_parts = [p.get("text", "") for p in parts if "text" in p]
                reply = "\n".join(t for t in text_parts if t).strip()
                return {
                    "reply": reply or "Ready when you are.",
                    "tool_calls": executed_tools,
                    "avatar_state": "alert" if alert_triggered else "idle",
                    "model": self.config.model,
                    "tier": self.config.tier,
                    "mode": "gemini_api",
                }

            fn_responses = []
            for call in fn_calls:
                name = call.get("name", "")
                args = call.get("args") or {}
                result = self.router.execute(name, args)
                if result.get("alert"):
                    alert_triggered = True
                executed_tools.append({"name": name, "args": args, "result": result})
                fn_responses.append(
                    {
                        "functionResponse": {
                            "name": name,
                            "response": result,
                        }
                    }
                )
            contents.append({"role": "user", "parts": fn_responses})

        return {
            "reply": "Completed tool checks. Review the cards below or open Desktop Workbench for sign-off.",
            "tool_calls": executed_tools,
            "avatar_state": "alert" if alert_triggered else "idle",
            "model": self.config.model,
            "tier": self.config.tier,
            "mode": "gemini_api",
        }

    def _run_local_router(self, safe_message: str) -> Dict[str, Any]:
        lower = safe_message.lower().strip()

        # Check for grading / pass / fail attempts (Human-in-the-loop guardrail)
        if any(
            kw in lower
            for kw in ("grade ", "pass or fail", "mark this", "sign off", "approve competence")
        ) and "desktop" not in lower and "handoff" not in lower:
            handoff = self.router.execute(
                "get_desktop_handoff_link", {"target_module": "VIVA"}
            )
            return {
                "reply": (
                    "I can't grade, pass, fail, or sign off learner competence. "
                    "Final judgement stays with you on the Desktop Workbench.\n\n"
                    f"Open sign-off queue: {handoff['url']}"
                ),
                "tool_calls": [{"name": "get_desktop_handoff_link", "result": handoff}],
                "avatar_state": "idle",
                "model": self.config.model,
                "tier": self.config.tier,
                "mode": "local_stub",
            }

        # Shortcut / intent: Check Gaps
        if "gap" in lower or "status" in lower or "pending" in lower or "ready for sign" in lower:
            flt = "ALL_TODAY"
            if "gap" in lower:
                flt = "GAPS_FLAGGED"
            elif "pending" in lower:
                flt = "PENDING_LINKS"
            elif "ready" in lower or "sign" in lower:
                flt = "READY_FOR_SIGNOFF"

            res = self.router.execute("get_session_status", {"filter": flt})
            lines = [f"**Session Check ({res['status']})** — {res['session_count']} active, {res['total_gaps']} gap(s) flagged:"]
            for s in res["sessions"]:
                lines.append(
                    f"- `{s['learner_code']}` ({s['unit_ref']} · {s['module']}): **{s['status']}** ({s['coverage_pct']}% coverage) — {s['summary']}"
                )
            lines.append("\nFinal judgement & sign-off remain on Desktop Workbench.")
            return {
                "reply": "\n".join(lines),
                "tool_calls": [{"name": "get_session_status", "result": res}],
                "avatar_state": "alert" if res.get("alert") else "idle",
                "model": self.config.model,
                "tier": self.config.tier,
                "mode": "local_stub",
            }

        # Shortcut / intent: Desktop Sign-off / Handoff
        if "desktop" in lower or "sign-off" in lower or "signoff" in lower or "handoff" in lower or "workbench" in lower:
            module = "VIVA"
            for mod in ("BRIEF", "VOICE_LIVE", "VOICE", "LENS", "VIVA"):
                if mod.lower().replace("_", " ") in lower or mod.lower() in lower:
                    module = mod
                    break
            res = self.router.execute(
                "get_desktop_handoff_link", {"target_module": module}
            )
            return {
                "reply": (
                    f"**Desktop Workbench Handoff ({res['target_module']})**\n"
                    f"Open your authenticated sign-off queue here:\n{res['url']}"
                ),
                "tool_calls": [{"name": "get_desktop_handoff_link", "result": res}],
                "avatar_state": "idle",
                "model": self.config.model,
                "tier": self.config.tier,
                "mode": "local_stub",
            }

        # Shortcut / intent: Voice Live link
        if "live" in lower or any(
            env in lower for env in ("workshop", "kitchen", "salon", "care lab", "studio")
        ):
            env_type = "OTHER_CONTROLLED"
            if "workshop" in lower:
                env_type = "WORKSHOP_BAY"
            elif "studio" in lower:
                env_type = "STUDIO_STAGE"
            elif "kitchen" in lower:
                env_type = "TRAINING_KITCHEN"
            elif "care" in lower:
                env_type = "SIMULATED_CARE_LAB"
            elif "salon" in lower:
                env_type = "TRAINING_SALON"

            unit_match = re.search(r"\b([A-Z]{2,6}-\d{2,4})\b", safe_message.upper())
            code_match = re.search(r"\b(LRN-\d{2,5})\b", safe_message.upper())
            res = self.router.execute(
                "create_live_link",
                {
                    "unit_ref": unit_match.group(1) if unit_match else "PRAC-301",
                    "learner_code": code_match.group(1) if code_match else "LRN-204",
                    "environment_type": env_type,
                },
            )
            return {
                "reply": (
                    f"**Sherlock Voice Live Link Ready** (`{res['learner_code']}` · {res['unit_ref']})\n"
                    f"- Environment: `{res['environment_type']}`\n"
                    f"- Mandatory gate: **10s Clear Room check** before camera opens\n"
                    f"- Share URL: {res['share_url']}"
                ),
                "tool_calls": [{"name": "create_live_link", "result": res}],
                "avatar_state": "idle",
                "model": self.config.model,
                "tier": self.config.tier,
                "mode": "local_stub",
            }

        # Shortcut / intent: Send Viva Link
        if "viva" in lower:
            unit_match = re.search(r"\b([A-Z]{2,6}-\d{2,4})\b", safe_message.upper())
            code_match = re.search(r"\b(LRN-\d{2,5})\b", safe_message.upper())
            res = self.router.execute(
                "create_viva_link",
                {
                    "unit_ref": unit_match.group(1) if unit_match else "UNIT-302",
                    "learner_code": code_match.group(1) if code_match else "LRN-402",
                },
            )
            return {
                "reply": (
                    f"**5-Question Audio Viva Link Ready** (`{res['learner_code']}` · {res['unit_ref']})\n"
                    f"- Zero-PII link (expires in {res['expiry_hours']}h)\n"
                    f"- Share URL: {res['share_url']}"
                ),
                "tool_calls": [{"name": "create_viva_link", "result": res}],
                "avatar_state": "idle",
                "model": self.config.model,
                "tier": self.config.tier,
                "mode": "local_stub",
            }

        # Shortcut / intent: Audit Brief
        if "audit" in lower or "brief" in lower or len(safe_message) > 140:
            brief_text = safe_message
            if lower in ("audit brief", "audit a brief"):
                brief_text = (
                    "Level 3 Task: Explain the health and safety checks required before "
                    "isolating a commercial circuit in your workplace and justify your PPE choice."
                )
            res = self.router.execute(
                "audit_brief",
                {"brief_text": brief_text, "qualification_level": "Level 3 Vocational"},
            )
            if res.get("status") == "LENS_REDIRECT":
                return {
                    "reply": f"{res['message']}\n\nDesktop link: {res['desktop_handoff_url']}",
                    "tool_calls": [{"name": "audit_brief", "result": res}],
                    "avatar_state": "alert",
                    "model": self.config.model,
                    "tier": self.config.tier,
                    "mode": "local_stub",
                }
            qs = "\n".join(
                f"{i + 1}. {q}" for i, q in enumerate(res["verification_questions"])
            )
            return {
                "reply": (
                    f"**Sherlock Brief Audit ({res['audit_id']})**\n"
                    f"- Suitability: `{res['criteria_suitability']}`\n"
                    f"- LLM-cheat risk: `{res['llm_cheat_risk']}`\n"
                    f"- Missing target verbs: {', '.join(res['command_verb_alignment']['missing_verbs']) or 'None'}\n\n"
                    f"**5 Spoken Verification Questions:**\n{qs}"
                ),
                "tool_calls": [{"name": "audit_brief", "result": res}],
                "avatar_state": "idle",
                "model": self.config.model,
                "tier": self.config.tier,
                "mode": "local_stub",
            }

        # Compliance Q&A fallback
        topic = "SUITE_ROUTING"
        if "gdpr" in lower or "dpia" in lower or "pii" in lower:
            topic = "DPIA_GDPR"
        elif "ofqual" in lower or "jcq" in lower or "grade" in lower:
            topic = "OFQUAL_JCQ"
        elif "verb" in lower:
            topic = "COMMAND_VERBS"
        elif "price" in lower or "pricing" in lower or "cost" in lower or "token" in lower:
            topic = "PRICING_PLANS"

        res = self.router.execute(
            "answer_compliance_qa", {"topic": topic, "question": safe_message}
        )
        return {
            "reply": res["guidance"],
            "tool_calls": [{"name": "answer_compliance_qa", "result": res}],
            "avatar_state": "idle",
            "model": self.config.model,
            "tier": self.config.tier,
            "mode": "local_stub",
        }
