from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from PIL import Image

from schemas.models import (
    AkuDecompositionResult,
    ClozeBatchResult,
    McqBatchResult,
)
from .notion_parser import ParsedNotionDocument


def _repo_root() -> Path:
    # Tìm thư mục chứa `rules/` đi ngược từ tệp hiện tại hoặc thư mục làm việc
    candidates = [
        Path.cwd(),
        Path(__file__).resolve().parents[2],
    ]
    for base in candidates:
        if (base / "rules").is_dir():
            return base
    raise FileNotFoundError("Không tìm thấy thư mục `rules/` của kho mã nguồn.")


def load_rule_bundle() -> dict[str, str]:
    root = _repo_root()
    return {
        "ump_exam_logic": (root / "rules/ump_exam_logic.md").read_text(encoding="utf-8"),
        "closed_world_policy": (root / "rules/closed_world_policy.md").read_text(encoding="utf-8"),
        "verified_sources": (root / "rules/verified_sources.yaml").read_text(encoding="utf-8"),
        "decompose_aku": (root / "rules/prompts/decompose_aku.md").read_text(encoding="utf-8"),
        "generate_mcq": (root / "rules/prompts/generate_mcq.md").read_text(encoding="utf-8"),
        "generate_cloze": (root / "rules/prompts/generate_cloze.md").read_text(encoding="utf-8"),
    }


def build_agent_prompt_pack(
    doc: ParsedNotionDocument,
    card_type: Literal["mcq", "cloze", "both"],
    output_dir: str | Path,
) -> Path:
    """
    Chế độ Hybrid 1 (Không tốn phí API): đóng gói toàn bộ luật UMP, chính sách đóng nguồn,
    danh mục nguồn chính thống và dữ liệu Notion đã parse thành 1 tệp Markdown chỉ dẫn sẵn sàng
    đưa cho AI Agent (Gemini, Copilot, Codex, Cursor...).
    """
    rules = load_rule_bundle()
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    sections_md: list[str] = []
    for idx, sec in enumerate(doc.sections, start=1):
        img_notes = ""
        if sec.images:
            img_list = "\n".join(
                f"  - `{im.normalized_name}` (Tag Anki: `{im.anki_img_tag}`)"
                for im in sec.images
            )
            img_notes = f"\n**Hình ảnh gắn mục này:**\n{img_list}\n"
        sections_md.append(
            f"### Mục {idx}: `{sec.breadcrumb}`\n\n{sec.content}\n{img_notes}"
        )

    card_prompt_blocks: list[str] = []
    if card_type in ("mcq", "both"):
        card_prompt_blocks.append(rules["generate_mcq"])
    if card_type in ("cloze", "both"):
        card_prompt_blocks.append(rules["generate_cloze"])

    pack_content = "\n\n---\n\n".join(
        [
            f"# GÓI NGỮ CẢNH BIÊN SOẠN ANKI CHUẨN UMP — MODULE: `{doc.module_tag}`",
            rules["ump_exam_logic"],
            rules["closed_world_policy"],
            "## Danh mục nguồn y khoa chính thống (Whitelist)\n```yaml\n"
            + rules["verified_sources"]
            + "\n```",
            rules["decompose_aku"],
            *card_prompt_blocks,
            "## NỘI DUNG BÀI SOẠN NOTION ĐÃ TIỀN XỬ LÝ (NGUỒN ĐÓNG)\n\n"
            + "\n\n---\n\n".join(sections_md),
        ]
    )

    prompt_path = out / f"agent_prompt_pack_{doc.module_tag.lower()}.md"
    prompt_path.write_text(pack_content, encoding="utf-8", newline="\n")
    return prompt_path


class GeminiAnkiGenerator:
    """
    Chế độ Hybrid 2 (Tự động hóa hoàn toàn qua Gemini API):
    Gửi văn bản + hình ảnh Notion và ép đầu ra JSON Schema bằng Structured Outputs.
    """

    def __init__(self, api_key: str | None = None, model: str | None = None):
        try:
            from google import genai  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "Chưa cài thư viện `google-genai`. Hãy chạy: pip install -e '.[gemini]'"
            ) from exc

        resolved_key = api_key or os.getenv("GEMINI_API_KEY")
        if not resolved_key:
            raise RuntimeError(
                "Thiếu biến môi trường GEMINI_API_KEY. Hãy cấu hình trong tệp .env."
            )

        self._genai = genai
        self.client = genai.Client(api_key=resolved_key)
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-2.5-pro")
        self.rules = load_rule_bundle()

    def _build_multimodal_contents(
        self, prompt_text: str, doc: ParsedNotionDocument
    ) -> list:
        contents: list = [prompt_text]
        for img in doc.all_images:
            if img.source_path and Path(img.source_path).exists():
                contents.append(
                    f"Hình ảnh đính kèm: `{img.normalized_name}` thuộc mục `{img.section_breadcrumb}` (tag: `{img.anki_img_tag}`)"
                )
                contents.append(Image.open(img.source_path))
        return contents

    def decompose_akus(self, doc: ParsedNotionDocument) -> AkuDecompositionResult:
        from google.genai import types  # type: ignore

        prompt = "\n\n".join(
            [
                self.rules["ump_exam_logic"],
                self.rules["closed_world_policy"],
                self.rules["decompose_aku"],
                f"Module Tag: {doc.module_tag}",
                "Dữ liệu bài học Notion (JSON):\n"
                + json.dumps(doc.to_serializable_dict(), ensure_ascii=False, indent=2),
            ]
        )
        contents = self._build_multimodal_contents(prompt, doc)
        resp = self.client.models.generate_content(
            model=self.model,
            contents=contents,
            config=types.GenerateContentConfig(
                temperature=0.1,
                response_mime_type="application/json",
                response_schema=AkuDecompositionResult,
            ),
        )
        return AkuDecompositionResult.model_validate_json(resp.text)

    def generate_mcq_cards(
        self, doc: ParsedNotionDocument, aku_result: AkuDecompositionResult
    ) -> McqBatchResult:
        from google.genai import types  # type: ignore

        prompt = "\n\n".join(
            [
                self.rules["ump_exam_logic"],
                self.rules["closed_world_policy"],
                self.rules["verified_sources"],
                self.rules["generate_mcq"],
                f"Module Tag: {doc.module_tag}",
                "Danh sách AKU bắt buộc phủ 100%:\n" + aku_result.model_dump_json(indent=2),
                "Văn bản nguồn Notion:\n"
                + json.dumps(doc.to_serializable_dict(), ensure_ascii=False, indent=2),
            ]
        )
        contents = self._build_multimodal_contents(prompt, doc)
        resp = self.client.models.generate_content(
            model=self.model,
            contents=contents,
            config=types.GenerateContentConfig(
                temperature=0.2,
                response_mime_type="application/json",
                response_schema=McqBatchResult,
            ),
        )
        return McqBatchResult.model_validate_json(resp.text)

    def generate_cloze_cards(
        self, doc: ParsedNotionDocument, aku_result: AkuDecompositionResult
    ) -> ClozeBatchResult:
        from google.genai import types  # type: ignore

        prompt = "\n\n".join(
            [
                self.rules["ump_exam_logic"],
                self.rules["closed_world_policy"],
                self.rules["verified_sources"],
                self.rules["generate_cloze"],
                f"Module Tag: {doc.module_tag}",
                "Danh sách AKU bắt buộc phủ 100%:\n" + aku_result.model_dump_json(indent=2),
                "Văn bản nguồn Notion:\n"
                + json.dumps(doc.to_serializable_dict(), ensure_ascii=False, indent=2),
            ]
        )
        contents = self._build_multimodal_contents(prompt, doc)
        resp = self.client.models.generate_content(
            model=self.model,
            contents=contents,
            config=types.GenerateContentConfig(
                temperature=0.2,
                response_mime_type="application/json",
                response_schema=ClozeBatchResult,
            ),
        )
        return ClozeBatchResult.model_validate_json(resp.text)
