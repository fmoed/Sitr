"""Tests for OllamaVLMOCR prompt, orientation, preprocessing, concurrency, and retries."""

from __future__ import annotations

import base64
import io
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
from PIL import Image, ImageDraw

from sitr.ocr.ollama_vlm import OllamaVLMOCR, _OCR_PROMPT
from sitr.ocr.orientation import apply_rotation_cw


class TestOllamaVLMOCR:
    def test_prompt_instructions(self) -> None:
        prompt_lower = _OCR_PROMPT.lower()
        assert "header" in prompt_lower
        assert "footer" in prompt_lower
        assert "watermark" in prompt_lower
        assert "rtl" in prompt_lower
        assert "yyyy/mm/dd" in prompt_lower
        assert "[غير واضح]" in _OCR_PROMPT
        # English table, reading-order, and token-fidelity guardrails.
        assert "github-flavored markdown" in prompt_lower
        assert "never drop" in prompt_lower
        assert "summary" in prompt_lower
        assert "28-feb-2027" in prompt_lower
        assert "1 day" in prompt_lower
        assert "lot" in prompt_lower

    def test_defaults_use_higher_dpi_and_auto_orient(self) -> None:
        ocr = OllamaVLMOCR()
        assert ocr.render_scale == 3.0
        assert ocr.auto_orient is True

    def test_call_ollama_sends_deterministic_options(self) -> None:
        ocr = OllamaVLMOCR(max_retries=0)
        captured_payload: dict = {}

        def fake_post(url: str, json: dict, timeout: float):
            captured_payload.update(json)
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            resp.json.return_value = {"response": "| A | B |\n|---|---|\n| 1 | 2 |"}
            return resp

        with patch("sitr.ocr.ollama_vlm.httpx.post", side_effect=fake_post):
            out = ocr._call_ollama_vlm("img_b64", page_num=1)

        assert "| A | B |" in out
        assert captured_payload["options"]["temperature"] == 0.0
        assert captured_payload["options"]["num_predict"] == 4096

    def test_load_image_auto_orients_sideways_scan_and_preprocesses(
        self, tmp_path: Path
    ) -> None:
        img = Image.new("RGB", (400, 600), color=(245, 245, 245))
        draw = ImageDraw.Draw(img)
        for row in range(18):
            y = 40 + row * 26
            for x in range(36, 350, 44):
                draw.rectangle([x, y, x + 28, y + 8], fill=(30, 30, 30))

        sideways = apply_rotation_cw(img, 90)
        img_path = tmp_path / "sideways.png"
        sideways.save(img_path, format="PNG")

        ocr = OllamaVLMOCR(auto_orient=True, preprocess_scans=True)
        b64_pages = ocr._load_pages_as_base64(img_path)
        assert len(b64_pages) == 1

        decoded = Image.open(io.BytesIO(base64.b64decode(b64_pages[0])))
        assert decoded.size[1] > decoded.size[0]
        # Preprocessing preserves color for the VLM (no forced grayscale).
        assert decoded.mode == "RGB"

    def test_concurrency_preserves_strict_page_order(self, tmp_path: Path) -> None:
        dummy_pdf = tmp_path / "multi.pdf"
        dummy_pdf.write_bytes(b"%PDF-1.4 dummy")

        ocr = OllamaVLMOCR(max_concurrency=3, max_retries=0)
        fake_images = ["img1", "img2", "img3"]
        delays = {"img1": 0.08, "img2": 0.01, "img3": 0.04}

        def fake_post(url: str, json: dict, timeout: float):
            img = json["images"][0]
            time.sleep(delays[img])
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            resp.json.return_value = {"response": f"PAGE_{img}"}
            return resp

        with (
            patch.object(ocr, "_load_pages_as_base64", return_value=fake_images),
            patch("sitr.ocr.ollama_vlm.httpx.post", side_effect=fake_post),
        ):
            result = ocr.extract_markdown(dummy_pdf)

        assert result == "PAGE_img1\n\n---\n\nPAGE_img2\n\n---\n\nPAGE_img3"

    def test_retries_on_transient_http_error_then_succeeds(self) -> None:
        ocr = OllamaVLMOCR(max_retries=2)
        call_count = 0

        def flaky_post(url: str, json: dict, timeout: float):
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise httpx.ConnectError("transient failure")
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            resp.json.return_value = {"response": "recovered markdown"}
            return resp

        with (
            patch("sitr.ocr.ollama_vlm.httpx.post", side_effect=flaky_post),
            patch("sitr.ocr.ollama_vlm.time.sleep", return_value=None),
        ):
            result = ocr._call_ollama_vlm("img1", page_num=1)

        assert result == "recovered markdown"
        assert call_count == 3

    def test_raises_after_exhausting_retries(self) -> None:
        ocr = OllamaVLMOCR(max_retries=1)

        with (
            patch(
                "sitr.ocr.ollama_vlm.httpx.post",
                side_effect=httpx.ConnectError("still down"),
            ) as mock_post,
            patch("sitr.ocr.ollama_vlm.time.sleep", return_value=None),
        ):
            with pytest.raises(RuntimeError, match="page 2"):
                ocr._call_ollama_vlm("img2", page_num=2)

        assert mock_post.call_count == 2
