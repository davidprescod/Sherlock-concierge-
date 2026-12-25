"""Unit and integration tests for Sherlock PWA backend and guardrails."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from sherlock.audit_log import MetadataAuditLogger
from sherlock.config import DEFAULT_MODEL, SYSTEM_INSTRUCTION, load_config
from sherlock.orchestrator import SherlockOrchestrator
from sherlock.pii_filter import preflight_brief_check, strip_pii
from sherlock.tools import TOOL_DECLARATIONS, SherlockStubBackend, ToolRouter


class TestSherlockConfig(unittest.TestCase):
    def test_model_and_tier_keys(self):
        old_prod = os.environ.get("SHERLOCK_PROD_KEY")
        old_trial = os.environ.get("SHERLOCK_TRIAL_KEY")
        try:
            os.environ["SHERLOCK_PROD_KEY"] = "prod-secret"
            os.environ["SHERLOCK_TRIAL_KEY"] = "trial-secret"
            prod_cfg = load_config("prod")
            trial_cfg = load_config("trial")
            self.assertEqual(prod_cfg.model, DEFAULT_MODEL)
            self.assertEqual(prod_cfg.model, "gemini-3.5-flash-lite")
            self.assertEqual(prod_cfg.api_key, "prod-secret")
            self.assertEqual(trial_cfg.api_key, "trial-secret")
        finally:
            if old_prod is None:
                os.environ.pop("SHERLOCK_PROD_KEY", None)
            else:
                os.environ["SHERLOCK_PROD_KEY"] = old_prod
            if old_trial is None:
                os.environ.pop("SHERLOCK_TRIAL_KEY", None)
            else:
                os.environ["SHERLOCK_TRIAL_KEY"] = old_trial

    def test_system_instruction_guardrails(self):
        self.assertIn("HUMAN-IN-THE-LOOP", SYSTEM_INSTRUCTION)
        self.assertIn("Sherlock Lens", SYSTEM_INSTRUCTION)
        self.assertIn("ZERO PII IN CHAT", SYSTEM_INSTRUCTION)


class TestPiiFilterAndGuardrails(unittest.TestCase):
    def test_strip_pii(self):
        raw = "Contact jane.doe@example.co.uk or 07700 900123, NINO QQ123456C, DOB: 12/04/1999"
        res = strip_pii(raw)
        self.assertNotIn("jane.doe@example.co.uk", res.sanitized_text)
        self.assertNotIn("07700 900123", res.sanitized_text)
        self.assertNotIn("QQ123456C", res.sanitized_text)
        self.assertIn("[REDACTED_EMAIL]", res.sanitized_text)
        self.assertIn("[REDACTED_PHONE]", res.sanitized_text)
        self.assertIn("[REDACTED_NINO]", res.sanitized_text)
        self.assertIn("[REDACTED_DOB]", res.sanitized_text)

    def test_oversized_brief_redirects_to_lens(self):
        huge = "A" * 5000
        res = preflight_brief_check(huge, max_chars=4500)
        self.assertTrue(res.blocked)
        self.assertEqual(res.redirect_module, "LENS")


class TestToolsAndOrchestrator(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self.tmp.name) / "audit.jsonl"
        self.logger = MetadataAuditLogger(str(self.log_path))
        self.cfg = load_config("prod")
        self.backend = SherlockStubBackend(self.cfg)
        self.router = ToolRouter(self.backend, self.logger)
        self.orchestrator = SherlockOrchestrator(self.cfg, self.router, self.logger)

    def tearDown(self):
        self.tmp.cleanup()

    def test_six_tool_declarations_present(self):
        names = [t["name"] for t in TOOL_DECLARATIONS]
        self.assertEqual(
            names,
            [
                "audit_brief",
                "create_viva_link",
                "create_live_link",
                "get_session_status",
                "get_desktop_handoff_link",
                "answer_compliance_qa",
            ],
        )

    def test_create_live_link_enforces_clear_room_check(self):
        res = self.router.execute(
            "create_live_link",
            {
                "unit_ref": "PRAC-101",
                "learner_code": "LRN-77",
                "environment_type": "WORKSHOP_BAY",
            },
        )
        self.assertEqual(res["status"], "LIVE_LINK_CREATED")
        self.assertTrue(res["clear_room_check_mandatory"])
        self.assertEqual(res["clear_room_check_seconds"], 10)

    def test_gaps_flagged_triggers_alert_avatar(self):
        resp = self.orchestrator.handle_message("Check Gaps")
        self.assertEqual(resp["avatar_state"], "alert")
        self.assertEqual(resp["tool_calls"][0]["name"], "get_session_status")

    def test_portfolio_upload_redirects_to_lens_with_alert(self):
        resp = self.orchestrator.handle_message(
            "Here is the learner's portfolio to assess: " + ("evidence " * 200)
        )
        self.assertEqual(resp["avatar_state"], "alert")
        self.assertIn("Sherlock Lens", resp["reply"])

    def test_metadata_only_logging_has_no_transcripts(self):
        secret_phrase = "CONFIDENTIAL_WORKPLACE_XYZ_07700900123"
        self.orchestrator.handle_message(
            f"Audit brief for {secret_phrase} learner@example.com"
        )
        raw_log = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn(secret_phrase, raw_log)
        self.assertNotIn("learner@example.com", raw_log)
        entry = json.loads(raw_log.strip().splitlines()[-1])
        self.assertEqual(
            set(entry.keys()),
            {"timestamp", "tool_name", "learner_code", "status"},
        )


if __name__ == "__main__":
    unittest.main()
