"""Tests for FastAPI endpoints and Typer CLI commands."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from sitr.api import create_app
from sitr.config import SitrSettings

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_MD = REPO_ROOT / "samples" / "sample_contract_ar.md"


def _resolve_sitr_cmd() -> list[str]:
    """Locate the `sitr` CLI in the active environment (CI, venv, or Windows)."""
    exe_name = "sitr.exe" if sys.platform == "win32" else "sitr"
    candidate = Path(sys.executable).parent / exe_name
    if candidate.is_file():
        return [str(candidate)]
    found = shutil.which("sitr")
    if found:
        return [found]
    return [sys.executable, "-m", "sitr.cli"]


def _isolated_settings(tmp_path: Path) -> SitrSettings:
    return SitrSettings(
        ocr_backend="passthrough",
        detector_backends=["arabic_regex"],
        decision_backend="heuristic",
        review_log_enabled=True,
        review_log_mode="full",
        review_log_format="sqlite",
        review_log_path=tmp_path / "api_corrections.sqlite",
        data_dir=tmp_path / "data",
        policies_path=tmp_path / "policies.json",
        custom_rules_path=tmp_path / "custom_rules.json",
    )


def test_api_config_and_index_ui(tmp_path: Path) -> None:
    client = TestClient(create_app(_isolated_settings(tmp_path)))

    cfg_resp = client.get("/api/config")
    assert cfg_resp.status_code == 200
    cfg = cfg_resp.json()
    assert cfg["ocr_backend"] == "passthrough"
    assert cfg["detector_backends"] == ["arabic_regex"]
    assert cfg["decision_backend"] == "heuristic"
    assert cfg["review_log"]["enabled"] is True
    assert cfg["review_log"]["mode"] == "full"

    ui_resp = client.get("/")
    assert ui_resp.status_code == 200
    assert "text/html" in ui_resp.headers["content-type"]
    assert "Sitr" in ui_resp.text
    for expected in [
        'data-filter="ALL"',
        'data-filter="REDACT"',
        'data-filter="REVIEW"',
        'data-filter="KEEP"',
        'id="reviewPanel"',
        'id="reviewTable"',
        'id="reviewTableBody"',
        'id="reviewFilterPill"',
        'id="reviewSearchInput"',
        'id="btnNextReview"',
    ]:
        assert expected in ui_resp.text, f"Missing UI element: {expected}"

    js_resp = client.get("/static/app.js")
    assert js_resp.status_code == 200
    css_resp = client.get("/static/style.css")
    assert css_resp.status_code == 200


def test_api_document_workflow_gate_and_corrections(tmp_path: Path) -> None:
    client = TestClient(create_app(_isolated_settings(tmp_path)))
    sample_text = SAMPLE_MD.read_text(encoding="utf-8")

    # 1. Create document from JSON text
    create_resp = client.post(
        "/api/documents",
        json={"text": sample_text, "filename": "contract.md"},
    )
    assert create_resp.status_code == 200
    doc = create_resp.json()
    doc_id = doc["doc_id"]
    assert len(doc["spans"]) > 10

    # 2. Export must return 409 Conflict before resolving REVIEW spans
    blocked_resp = client.post(f"/api/documents/{doc_id}/export", json={"force": False})
    assert blocked_resp.status_code == 409
    blocked_body = blocked_resp.json()
    assert blocked_body["gate_passed"] is False
    assert blocked_body["unresolved_review_count"] > 0

    # 3. Resolve all REVIEW spans via /review endpoint
    review_spans = [s for s in doc["spans"] if s["decision"] == "REVIEW" and not s["resolved"]]
    assert len(review_spans) > 0
    for span in review_spans:
        rev_resp = client.post(
            f"/api/documents/{doc_id}/spans/{span['id']}/review",
            json={"human_decision": "REDACT"},
        )
        assert rev_resp.status_code == 200
        assert rev_resp.json()["event"]["event_type"] == "REVIEW_RESOLVED"

    # 4. Add a manual missed span
    marker = "حي العليا"
    start_idx = doc["raw_markdown"].index(marker)
    manual_resp = client.post(
        f"/api/documents/{doc_id}/spans/manual",
        json={
            "start": start_idx,
            "end": start_idx + len(marker),
            "entity_type": "ADDRESS",
        },
    )
    assert manual_resp.status_code == 200
    assert manual_resp.json()["event"]["event_type"] == "MANUAL_ADD_MISSED"

    # 5. Export must now return 200 with gate_passed=True and zero leak warnings
    export_resp = client.post(f"/api/documents/{doc_id}/export", json={"force": False})
    assert export_resp.status_code == 200
    export_body = export_resp.json()
    assert export_body["gate_passed"] is True
    assert export_body["unresolved_review_count"] == 0
    assert export_body["leak_warnings"] == []
    assert marker not in export_body["redacted_markdown"]

    # 6. Verify corrections stats and JSONL export
    stats_resp = client.get("/api/corrections/stats")
    assert stats_resp.status_code == 200
    stats = stats_resp.json()
    assert stats["total_events"] == len(review_spans) + 1
    assert stats["by_event_type"]["MANUAL_ADD_MISSED"] == 1
    assert stats["by_event_type"]["REVIEW_RESOLVED"] == len(review_spans)

    jsonl_resp = client.get("/api/corrections/export")
    assert jsonl_resp.status_code == 200
    assert "corrections.jsonl" in jsonl_resp.headers.get("content-disposition", "")
    lines = [json.loads(line) for line in jsonl_resp.text.splitlines() if line.strip()]
    assert len(lines) == len(review_spans) + 1


def test_api_file_upload_markdown(tmp_path: Path) -> None:
    client = TestClient(create_app(_isolated_settings(tmp_path)))

    with SAMPLE_MD.open("rb") as fh:
        resp = client.post(
            "/api/documents",
            files={"file": ("uploaded_contract.md", fh, "text/markdown")},
        )
    assert resp.status_code == 200
    doc = resp.json()
    assert doc["filename"] == "uploaded_contract.md"
    assert len(doc["spans"]) > 10


def test_cli_check_env_and_redact(tmp_path: Path) -> None:
    sitr_cmd = _resolve_sitr_cmd()
    # check-env
    check_res = subprocess.run(
        [*sitr_cmd, "check-env"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert check_res.returncode == 0
    assert "OCR Backend" in check_res.stdout
    assert "Detector Backends" in check_res.stdout

    # The sample contract contains unresolved REVIEW spans (percentages/
    # dates): `--force` is deprecated/ignored and must NOT bypass the gate —
    # exit code 2 and NO output files written.
    out_md = tmp_path / "redacted.md"
    map_json = tmp_path / "mapping.json"
    blocked_res = subprocess.run(
        [
            *sitr_cmd,
            "redact",
            str(SAMPLE_MD),
            "--out",
            str(out_md),
            "--mapping-out",
            str(map_json),
            "--force",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert blocked_res.returncode == 2
    assert not out_md.exists()
    assert not map_json.exists()

    # A clean document (only high-confidence REDACT spans, nothing in the
    # REVIEW band) redacts successfully without any force flag.
    clean_md = tmp_path / "clean.md"
    clean_md.write_text(
        "Contact contracts@nokhba-tech.example about the 25,000.00 USD "
        "payment to account SA4420000001234567891234.\n",
        encoding="utf-8",
    )
    redact_res = subprocess.run(
        [
            *sitr_cmd,
            "redact",
            str(clean_md),
            "--out",
            str(out_md),
            "--mapping-out",
            str(map_json),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert redact_res.returncode == 0, redact_res.stdout + redact_res.stderr
    assert out_md.exists()
    assert map_json.exists()

    redacted_text = out_md.read_text(encoding="utf-8")
    assert "SA4420000001234567891234" not in redacted_text
    assert "contracts@nokhba-tech.example" not in redacted_text
    mapping = json.loads(map_json.read_text(encoding="utf-8"))
    assert len(mapping) > 0
