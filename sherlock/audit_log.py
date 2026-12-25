"""Zero-PII metadata-only audit logger.

Persists ONLY: timestamp, tool_name, learner_code, status.
Never persists raw chat transcripts, brief text, or learner PII.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

from .pii_filter import sanitize_learner_code


class MetadataAuditLogger:
    def __init__(self, log_path: str = "data/audit_log.jsonl") -> None:
        self.log_path = Path(log_path)

    def log_event(
        self,
        tool_name: str,
        status: str,
        learner_code: str = "N/A",
    ) -> Dict[str, str]:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tool_name": str(tool_name)[:64],
            "learner_code": sanitize_learner_code(learner_code)
            if learner_code not in ("", "N/A")
            else "N/A",
            "status": str(status)[:64],
        }
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        return entry

    def recent_events(self, limit: int = 25) -> List[Dict[str, str]]:
        if not self.log_path.exists():
            return []
        lines = self.log_path.read_text(encoding="utf-8").splitlines()
        events: List[Dict[str, str]] = []
        for line in lines[-limit:]:
            if not line.strip():
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return list(reversed(events))
