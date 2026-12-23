"""Tests for persistent label policies, bulk decisions, custom detection rules, and reanalysis."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sitr.api import create_app
from sitr.config import SitrSettings
from sitr.detectors.custom_rules import CustomRulesDetector, CustomRulesStore
from sitr.pipeline import SitrPipeline
from sitr.schemas import CustomRule, Decision, EntityType


def _isolated_settings(tmp_path: Path) -> SitrSettings:
    return SitrSettings(
        ocr_backend="passthrough",
        detector_backends=["arabic_regex"],
        decision_backend="heuristic",
        review_log_enabled=True,
        review_log_mode="full",
        review_log_format="sqlite",
        review_log_path=tmp_path / "corrections.sqlite",
        data_dir=tmp_path / "data",
        policies_path=tmp_path / "policies.json",
        custom_rules_path=tmp_path / "custom_rules.json",
    )


def test_custom_rules_detector_match_types_and_casing(tmp_path: Path) -> None:
    rules_path = tmp_path / "custom_rules.json"
    store = CustomRulesStore(rules_path)
    store.save_rules(
        [
            CustomRule(
                id="r_exact",
                name="Exact Ali",
                pattern="Ali",
                match_type="exact",
                label="NAME",
                action=Decision.REDACT,
                case_sensitive=True,
                enabled=True,
            ),
            CustomRule(
                id="r_contains",
                name="Contains Project",
                pattern="Project Falcon",
                match_type="contains",
                label="CUSTOM",
                action=Decision.REVIEW,
                case_sensitive=False,
                enabled=True,
            ),
            CustomRule(
                id="r_regex",
                name="Internal Code",
                pattern=r"INT-\d{4}",
                match_type="regex",
                label="SECRET",
                action=Decision.REDACT,
                case_sensitive=True,
                enabled=True,
            ),
            CustomRule(
                id="r_disabled",
                name="Disabled Rule",
                pattern="California",
                match_type="contains",
                label="ADDRESS",
                action=Decision.REDACT,
                enabled=False,
            ),
        ]
    )

    detector = CustomRulesDetector(store)
    text = (
        "Ali visited California to review project falcon and code INT-4821 "
        "(note: ali lowercase should not match exact case-sensitive)."
    )
    spans = detector.detect(text)

    by_source = {s.source: s for s in spans}
    assert set(by_source.keys()) == {
        "custom_rule:r_exact",
        "custom_rule:r_contains",
        "custom_rule:r_regex",
    }
    assert by_source["custom_rule:r_exact"].text == "Ali"
    assert by_source["custom_rule:r_exact"].entity_type == EntityType.PERSON
    assert by_source["custom_rule:r_exact"].forced_decision == Decision.REDACT

    assert by_source["custom_rule:r_contains"].text == "project falcon"
    assert by_source["custom_rule:r_contains"].entity_type == EntityType.CUSTOM
    assert by_source["custom_rule:r_contains"].forced_decision == Decision.REVIEW

    assert by_source["custom_rule:r_regex"].text == "INT-4821"
    assert by_source["custom_rule:r_regex"].entity_type == EntityType.SECRET
    assert by_source["custom_rule:r_regex"].forced_decision == Decision.REDACT


def test_custom_rule_invalid_regex_rejected() -> None:
    with pytest.raises(ValueError, match="Invalid regular expression"):
        CustomRule(
            name="Bad Regex",
            pattern="[unclosed(",
            match_type="regex",
            label="CUSTOM",
            action=Decision.REDACT,
        )


def test_pipeline_loads_file_based_custom_rules_and_policies(tmp_path: Path) -> None:
    settings = _isolated_settings(tmp_path)

    # Pre-populate both JSON files on disk before creating the pipeline
    settings.policies_path.write_text(
        json.dumps({"policies": {"DATE": "KEEP", "PERCENTAGE": "REDACT"}}),
        encoding="utf-8",
    )
    settings.custom_rules_path.write_text(
        json.dumps(
            {
                "rules": [
                    {
                        "id": "rule_acme",
                        "name": "Acme Holdings",
                        "pattern": "Acme Holdings Ltd",
                        "match_type": "contains",
                        "label": "PARTY",
                        "action": "REDACT",
                        "case_sensitive": False,
                        "enabled": True,
                    },
                    {
                        "id": "rule_keep_ref",
                        "name": "Keep Public Ref",
                        "pattern": "PUB-2026",
                        "match_type": "exact",
                        "label": "CONTRACT_ID",
                        "action": "KEEP",
                        "case_sensitive": True,
                        "enabled": True,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    pipeline = SitrPipeline(settings)
    doc = pipeline.ingest_markdown(
        "Agreement with Acme Holdings Ltd signed on 2026-05-12 with 15% penalty and ref PUB-2026.",
        filename="policy_test.md",
    )

    date_spans = [s for s in doc.spans if s.entity_type == EntityType.DATE]
    assert len(date_spans) >= 1
    assert all(s.decision == Decision.KEEP and s.resolved for s in date_spans)

    pct_spans = [s for s in doc.spans if s.entity_type == EntityType.PERCENTAGE]
    assert len(pct_spans) >= 1
    assert all(s.decision == Decision.REDACT and s.resolved for s in pct_spans)

    acme_spans = [s for s in doc.spans if s.text == "Acme Holdings Ltd"]
    assert len(acme_spans) == 1
    assert acme_spans[0].entity_type == EntityType.PARTY_NAME
    assert acme_spans[0].decision == Decision.REDACT

    pub_spans = [s for s in doc.spans if s.text == "PUB-2026"]
    assert len(pub_spans) == 1
    assert pub_spans[0].decision == Decision.KEEP

    # Because DATE and PERCENTAGE policies resolved the REVIEW items, export succeeds cleanly
    output = pipeline.export_redacted(doc)
    assert output.gate_passed is True
    assert "2026-05-12" in output.redacted_markdown
    assert "PUB-2026" in output.redacted_markdown
    assert "Acme Holdings Ltd" not in output.redacted_markdown
    assert "15%" not in output.redacted_markdown


def test_api_policies_and_bulk_decision_workflow(tmp_path: Path) -> None:
    client = TestClient(create_app(_isolated_settings(tmp_path)))

    # Config exposes policies_path and custom_rules_path
    cfg = client.get("/api/config").json()
    assert cfg["policies_path"].endswith("policies.json")
    assert cfg["custom_rules_path"].endswith("custom_rules.json")

    # Policies start empty
    pol_resp = client.get("/api/policies")
    assert pol_resp.status_code == 200
    assert pol_resp.json()["policies"] == {}
    assert "DATE" in pol_resp.json()["available_labels"]

    # Create a document with multiple dates
    text = "Contract effective 2026-01-10, reviewed 2026-06-15, expires 2027-01-10."
    doc = client.post("/api/documents", json={"text": text, "filename": "dates.md"}).json()
    doc_id = doc["doc_id"]
    date_spans = [s for s in doc["spans"] if s["entity_type"] == "DATE"]
    assert len(date_spans) == 3

    # Bulk-decide all DATE spans to KEEP and save as permanent policy
    bulk_resp = client.post(
        f"/api/documents/{doc_id}/bulk-decision",
        json={"label": "DATE", "decision": "KEEP", "save_as_policy": True},
    )
    assert bulk_resp.status_code == 200
    bulk_body = bulk_resp.json()
    assert bulk_body["updated_count"] == 3
    assert bulk_body["policy_saved"] is True
    assert bulk_body["policies"] == {"DATE": "KEEP"}
    for span in bulk_body["document"]["spans"]:
        if span["entity_type"] == "DATE":
            assert span["human_decision"] == "KEEP"
            assert span["resolved"] is True

    # New document automatically inherits the saved DATE -> KEEP policy
    doc2 = client.post(
        "/api/documents",
        json={"text": "Renewed on 2028-03-20.", "filename": "dates2.md"},
    ).json()
    date_spans2 = [s for s in doc2["spans"] if s["entity_type"] == "DATE"]
    assert len(date_spans2) == 1
    assert date_spans2[0]["decision"] == "KEEP"
    assert date_spans2[0]["resolved"] is True

    # Single-label POST, full PUT, single DELETE, and reset DELETE
    assert client.post("/api/policies/PERCENTAGE", json={"decision": "REDACT"}).status_code == 200
    assert client.get("/api/policies").json()["policies"] == {
        "DATE": "KEEP",
        "PERCENTAGE": "REDACT",
    }
    assert (
        client.put("/api/policies", json={"policies": {"DATE": "REDACT"}}).json()["policies"]
        == {"DATE": "REDACT"}
    )
    assert client.delete("/api/policies/DATE").json()["policies"] == {}
    assert client.post("/api/policies/INVALID_TYPE", json={"decision": "KEEP"}).status_code == 400


def test_api_custom_rules_crud_import_export_and_reanalyze(tmp_path: Path) -> None:
    client = TestClient(create_app(_isolated_settings(tmp_path)))

    # Initial document without custom rules misses "Helios Robotics"
    text = "Agreement with Helios Robotics regarding Project Nimbus and ref SEC-999."
    doc = client.post("/api/documents", json={"text": text, "filename": "custom.md"}).json()
    doc_id = doc["doc_id"]
    assert not any(s["text"] == "Helios Robotics" for s in doc["spans"])

    # Add a manual span to test preservation across reanalyze
    nimbus_idx = text.index("Project Nimbus")
    man_resp = client.post(
        f"/api/documents/{doc_id}/spans/manual",
        json={
            "start": nimbus_idx,
            "end": nimbus_idx + len("Project Nimbus"),
            "entity_type": "CUSTOM",
        },
    )
    assert man_resp.status_code == 200

    # Create custom rule via POST /api/rules
    create_resp = client.post(
        "/api/rules",
        json={
            "name": "Helios Vendor",
            "pattern": "Helios Robotics",
            "match_type": "contains",
            "label": "PARTY_NAME",
            "action": "REDACT",
            "case_sensitive": False,
            "enabled": True,
        },
    )
    assert create_resp.status_code == 200
    rule_id = create_resp.json()["rule"]["id"]
    assert len(create_resp.json()["rules"]) == 1

    # Invalid regex returns 400
    bad_resp = client.post(
        "/api/rules",
        json={"name": "Bad", "pattern": "(unclosed", "match_type": "regex"},
    )
    assert bad_resp.status_code == 400

    # Import additional rule via multipart JSON file (merge mode)
    import_payload = json.dumps(
        {
            "rules": [
                {
                    "id": "rule_sec_code",
                    "name": "Security Code",
                    "pattern": r"SEC-\d{3}",
                    "match_type": "regex",
                    "label": "SECRET",
                    "action": "REDACT",
                    "case_sensitive": True,
                    "enabled": True,
                }
            ]
        }
    ).encode("utf-8")
    imp_resp = client.post(
        "/api/rules/import",
        files={"file": ("rules.json", io.BytesIO(import_payload), "application/json")},
        data={"mode": "merge"},
    )
    assert imp_resp.status_code == 200
    assert imp_resp.json()["imported_count"] == 1
    assert len(imp_resp.json()["rules"]) == 2

    # Export rules as downloadable JSON
    exp_resp = client.get("/api/rules/export")
    assert exp_resp.status_code == 200
    assert "custom_rules.json" in exp_resp.headers.get("content-disposition", "")
    assert len(json.loads(exp_resp.text)["rules"]) == 2

    # Re-analyze active document -> picks up both custom rules AND preserves manual span
    re_resp = client.post(f"/api/documents/{doc_id}/reanalyze")
    assert re_resp.status_code == 200
    re_doc = re_resp.json()
    assert re_doc["doc_id"] == doc_id
    span_texts = {s["text"] for s in re_doc["spans"]}
    assert "Helios Robotics" in span_texts
    assert "SEC-999" in span_texts
    assert "Project Nimbus" in span_texts

    # Update rule (disable) and delete rule
    upd_resp = client.put(f"/api/rules/{rule_id}", json={"enabled": False})
    assert upd_resp.status_code == 200
    assert upd_resp.json()["rule"]["enabled"] is False

    del_resp = client.delete(f"/api/rules/{rule_id}")
    assert del_resp.status_code == 200
    assert len(del_resp.json()["rules"]) == 1
    assert client.delete(f"/api/rules/{rule_id}").status_code == 404

    # Replace mode via JSON body
    rep_resp = client.post(
        "/api/rules/import",
        json={
            "mode": "replace",
            "rules": [
                {
                    "name": "Only Rule",
                    "pattern": "Helios",
                    "match_type": "exact",
                    "label": "PARTY",
                    "action": "KEEP",
                }
            ],
        },
    )
    assert rep_resp.status_code == 200
    assert len(rep_resp.json()["rules"]) == 1
    assert rep_resp.json()["rules"][0]["name"] == "Only Rule"
