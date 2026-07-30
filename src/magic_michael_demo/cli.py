from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any


ALLOWED_DOMAINS = {
    "investor_view",
    "external_reference",
    "user_input",
    "ai_hypothesis",
    "market_outcome",
}


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _validate(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    source_ids: set[str] = set()

    for source in payload.get("sources", []):
        source_id = source.get("id")
        if not source_id:
            errors.append("source_missing_id")
            continue
        source_ids.add(source_id)
        if source.get("domain") not in ALLOWED_DOMAINS:
            errors.append(f"{source_id}:unknown_domain")
        if not source.get("published_at"):
            errors.append(f"{source_id}:missing_published_at")
        if not source.get("content"):
            errors.append(f"{source_id}:missing_content")

    for claim in payload.get("claims", []):
        for evidence_id in claim.get("evidence_ids", []):
            if evidence_id not in source_ids:
                errors.append(f"{claim.get('id', 'unknown')}:missing_evidence:{evidence_id}")
        if claim.get("kind") == "factual_candidate":
            domains = {
                source.get("domain")
                for source in payload.get("sources", [])
                if source.get("id") in claim.get("evidence_ids", [])
            }
            if domains == {"ai_hypothesis"}:
                errors.append(f"{claim.get('id', 'unknown')}:ai_only_fact")

    prediction = payload.get("prediction", {})
    if prediction:
        if not prediction.get("success_condition"):
            errors.append("prediction_missing_success_condition")
        if not prediction.get("failure_condition"):
            errors.append("prediction_missing_failure_condition")

    return errors


def build_result(payload: dict[str, Any]) -> dict[str, Any]:
    errors = _validate(payload)
    source_index = []
    for source in payload.get("sources", []):
        source_index.append(
            {
                "id": source["id"],
                "domain": source["domain"],
                "published_at": source["published_at"],
                "content_hash": _digest(source["content"]),
            }
        )

    return {
        "demo_version": "0.1.0",
        "generated_at": datetime.now().astimezone().isoformat(),
        "as_of": payload.get("as_of"),
        "question": payload.get("question"),
        "gate": {
            "status": "pass" if not errors else "fail",
            "errors": errors,
        },
        "source_index": source_index,
        "claims": payload.get("claims", []),
        "prediction": {
            **payload.get("prediction", {}),
            "status": "registered" if payload.get("prediction") and not errors else "rejected",
        },
        "audit_event": {
            "event_type": "demo_case_processed",
            "payload_hash": _digest(
                json.dumps(payload, ensure_ascii=False, sort_keys=True)
            ),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Magic Michael public demo.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    payload = json.loads(args.input.read_text(encoding="utf-8"))
    result = build_result(payload)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"{result['gate']['status']}: {args.output}")
    return 0 if result["gate"]["status"] == "pass" else 1
