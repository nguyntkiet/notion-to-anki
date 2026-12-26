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
    format_card_id,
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


NO_EXTERNAL_NOTES_DIRECTIVE = (
    "## CHẾ ĐỘ ĐÓNG NGUỒN TUYỆT ĐỐI (`--no-external-notes`)\n"
    "- Người dùng đã TẮT chế độ bổ sung kiến thức ngoài.\n"
    "- TUYỆT ĐỐI KHÔNG thêm bất kỳ kiến thức ngoài bài soạn Notion nào.\n"
    "- Với `Cloze card - KIET`: trường `note` BẮT BUỘC để chuỗi rỗng `\"\"`.\n"
    "- Với `MCQ - KIET`: trường `explanation` KHÔNG được chứa `<hr>` hay khối `[Bổ sung chính thống ...]`.\n"
    "- Trường `Source` / `source` chỉ ghi đường dẫn mục bài Notion (`TenFile.md > Heading`), không nối thêm nguồn ngoài."
)


def build_agent_prompt_pack(
    doc: ParsedNotionDocument,
    card_type: Literal["mcq", "cloze", "both"],
    output_dir: str | Path,
    allow_external_notes: bool = True,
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

    blocks = [
        f"# GÓI NGỮ CẢNH BIÊN SOẠN ANKI CHUẨN UMP — MODULE: `{doc.module_tag}`",
        rules["ump_exam_logic"],
        rules["closed_world_policy"],
    ]
    if allow_external_notes:
        blocks.append(
            "## Danh mục nguồn y khoa chính thống (Whitelist)\n```yaml\n"
            + rules["verified_sources"]
            + "\n```"
        )
    else:
        blocks.append(NO_EXTERNAL_NOTES_DIRECTIVE)

    blocks.extend(
        [
            rules["decompose_aku"],
            *card_prompt_blocks,
            "## NỘI DUNG BÀI SOẠN NOTION ĐÃ TIỀN XỬ LÝ (NGUỒN ĐÓNG)\n\n"
            + "\n\n---\n\n".join(sections_md),
        ]
    )

    pack_content = "\n\n---\n\n".join(blocks)

    prompt_path = out / f"agent_prompt_pack_{doc.module_tag.lower()}.md"
    prompt_path.write_text(pack_content, encoding="utf-8", newline="\n")
    return prompt_path


def _chunk_sections(
    sections: list,
    max_chars: int = 12000,
    max_images: int = 6,
) -> list[list]:
    """Chia danh sách section thành các cụm vừa đủ ngữ cảnh để tránh tràn token/bỏ sót chi tiết."""
    if not sections:
        return []
    chunks: list[list] = []
    current_chunk: list = []
    current_chars = 0
    current_imgs = 0

    for sec in sections:
        sec_chars = len(sec.breadcrumb) + len(sec.content) + 120
        sec_imgs = len(sec.images)
        if current_chunk and (
            current_chars + sec_chars > max_chars or current_imgs + sec_imgs > max_images
        ):
            chunks.append(current_chunk)
            current_chunk = []
            current_chars = 0
            current_imgs = 0
        current_chunk.append(sec)
        current_chars += sec_chars
        current_imgs += sec_imgs

    if current_chunk:
        chunks.append(current_chunk)
    return chunks


class GeminiAnkiGenerator:
    """
    Chế độ Hybrid 2 (Tự động hóa hoàn toàn qua Gemini API):
    Gửi văn bản + hình ảnh Notion theo từng cụm section và ép đầu ra JSON Schema bằng Structured Outputs.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        max_chars_per_chunk: int = 12000,
        max_images_per_chunk: int = 6,
    ):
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
        self.max_chars_per_chunk = max_chars_per_chunk
        self.max_images_per_chunk = max_images_per_chunk

    @staticmethod
    def _serialize_sections(doc: ParsedNotionDocument, sections: list) -> dict:
        from dataclasses import asdict

        return {
            "source_file": doc.source_file,
            "module_tag": doc.module_tag,
            "sections": [asdict(sec) for sec in sections],
        }

    def _build_multimodal_contents(self, prompt_text: str, sections: list) -> list:
        contents: list = [prompt_text]
        seen_paths: set[str] = set()
        for sec in sections:
            for img in sec.images:
                if img.source_path and Path(img.source_path).exists():
                    if img.source_path in seen_paths:
                        continue
                    seen_paths.add(img.source_path)
                    contents.append(
                        f"Hình ảnh đính kèm: `{img.normalized_name}` thuộc mục `{img.section_breadcrumb}` (tag: `{img.anki_img_tag}`)"
                    )
                    with Image.open(img.source_path) as pil_img:
                        contents.append(pil_img.copy())
        return contents

    def decompose_akus(self, doc: ParsedNotionDocument) -> AkuDecompositionResult:
        from google.genai import types  # type: ignore

        chunks = _chunk_sections(
            doc.sections,
            max_chars=self.max_chars_per_chunk,
            max_images=self.max_images_per_chunk,
        )
        all_akus = []
        aku_seq = 1

        for chunk_idx, sec_chunk in enumerate(chunks, start=1):
            payload = self._serialize_sections(doc, sec_chunk)
            prompt = "\n\n".join(
                [
                    self.rules["ump_exam_logic"],
                    self.rules["closed_world_policy"],
                    self.rules["decompose_aku"],
                    f"Module Tag: {doc.module_tag} (Phần {chunk_idx}/{len(chunks)})",
                    "Dữ liệu bài học Notion (JSON):\n"
                    + json.dumps(payload, ensure_ascii=False, indent=2),
                ]
            )
            contents = self._build_multimodal_contents(prompt, sec_chunk)
            resp = self.client.models.generate_content(
                model=self.model,
                contents=contents,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    response_mime_type="application/json",
                    response_schema=AkuDecompositionResult,
                ),
            )
            chunk_res = AkuDecompositionResult.model_validate_json(resp.text)
            for aku in chunk_res.akus:
                aku.aku_id = f"AKU_{aku_seq:03d}"
                aku_seq += 1
                all_akus.append(aku)

        return AkuDecompositionResult(
            module_tag=doc.module_tag,
            total_akus=len(all_akus),
            akus=all_akus,
        )

    def _generate_cards_chunked(
        self,
        doc: ParsedNotionDocument,
        aku_result: AkuDecompositionResult,
        card_kind: Literal["mcq", "cloze"],
        allow_external_notes: bool = True,
    ):
        from google.genai import types  # type: ignore

        schema_cls = McqBatchResult if card_kind == "mcq" else ClozeBatchResult
        prompt_rule = self.rules["generate_mcq"] if card_kind == "mcq" else self.rules["generate_cloze"]
        source_block = self.rules["verified_sources"] if allow_external_notes else NO_EXTERNAL_NOTES_DIRECTIVE

        chunks = _chunk_sections(
            doc.sections,
            max_chars=self.max_chars_per_chunk,
            max_images=self.max_images_per_chunk,
        )

        # Ánh xạ AKU vào từng chunk dựa theo section_breadcrumb
        assigned_akus: list[list] = [[] for _ in chunks]
        for aku in aku_result.akus:
            placed = False
            for idx, sec_chunk in enumerate(chunks):
                breadcrumbs = {s.breadcrumb for s in sec_chunk}
                if aku.section_breadcrumb in breadcrumbs or any(
                    aku.section_breadcrumb.startswith(b) or b.startswith(aku.section_breadcrumb)
                    for b in breadcrumbs
                ):
                    assigned_akus[idx].append(aku)
                    placed = True
                    break
            if not placed and chunks:
                assigned_akus[0].append(aku)

        all_cards = []
        covered_ids: set[str] = set()

        def _call_batch(sec_chunk: list, akus_subset: list, extra_note: str = ""):
            sub_aku = AkuDecompositionResult(
                module_tag=doc.module_tag,
                total_akus=len(akus_subset),
                akus=akus_subset,
            )
            payload = self._serialize_sections(doc, sec_chunk)
            parts = [
                self.rules["ump_exam_logic"],
                self.rules["closed_world_policy"],
                source_block,
                prompt_rule,
                f"Module Tag: {doc.module_tag}",
            ]
            if extra_note:
                parts.append(extra_note)
            parts.extend(
                [
                    "Danh sách AKU bắt buộc phủ 100%:\n" + sub_aku.model_dump_json(indent=2),
                    "Văn bản nguồn Notion:\n" + json.dumps(payload, ensure_ascii=False, indent=2),
                ]
            )
            contents = self._build_multimodal_contents("\n\n".join(parts), sec_chunk)
            resp = self.client.models.generate_content(
                model=self.model,
                contents=contents,
                config=types.GenerateContentConfig(
                    temperature=0.2,
                    response_mime_type="application/json",
                    response_schema=schema_cls,
                ),
            )
            return schema_cls.model_validate_json(resp.text)

        for sec_chunk, akus_subset in zip(chunks, assigned_akus):
            if not akus_subset:
                continue
            batch = _call_batch(sec_chunk, akus_subset)
            all_cards.extend(batch.cards)
            covered_ids.update(batch.covered_aku_ids)

        # Kiểm tra và sinh bù tối đa 1 lượt nếu vẫn còn AKU bị bỏ sót (Zero-Omission Retry)
        missing_ids = [a.aku_id for a in aku_result.akus if a.aku_id not in covered_ids]
        if missing_ids:
            missing_akus = [a for a in aku_result.akus if a.aku_id in set(missing_ids)]
            retry_note = (
                f"CẢNH BÁO ZERO-OMISSION: Các AKU sau chưa được phủ, BẮT BUỘC phải sinh đủ thẻ cho chúng: {missing_ids}"
            )
            batch_retry = _call_batch(doc.sections, missing_akus, extra_note=retry_note)
            all_cards.extend(batch_retry.cards)
            covered_ids.update(batch_retry.covered_aku_ids)

        # Đánh lại ID thẻ tuần tự theo quy ước <mon>_<bai>_<NNN> (bỏ năm học Y1/Y2/Y3...)
        id_source = deck_name or doc.module_tag
        for idx, card in enumerate(all_cards, start=1):
            card.id = format_card_id(id_source, idx)

        return schema_cls(cards=all_cards, covered_aku_ids=sorted(covered_ids))

    def generate_mcq_cards(
        self,
        doc: ParsedNotionDocument,
        aku_result: AkuDecompositionResult,
        allow_external_notes: bool = True,
        deck_name: str | None = None,
    ) -> McqBatchResult:
        return self._generate_cards_chunked(
            doc,
            aku_result,
            card_kind="mcq",
            allow_external_notes=allow_external_notes,
            deck_name=deck_name,
        )

    def generate_cloze_cards(
        self,
        doc: ParsedNotionDocument,
        aku_result: AkuDecompositionResult,
        allow_external_notes: bool = True,
        deck_name: str | None = None,
    ) -> ClozeBatchResult:
        return self._generate_cards_chunked(
            doc,
            aku_result,
            card_kind="cloze",
            allow_external_notes=allow_external_notes,
            deck_name=deck_name,
        )
