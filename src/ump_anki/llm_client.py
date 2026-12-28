from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Literal

from PIL import Image

from schemas.models import (
    AkuDecompositionResult,
    ClozeBatchResult,
    McqBatchResult,
    SlideIRBatchResult,
    build_card_id_prefix,
    format_card_id,
)
from .notion_parser import ParsedNotionDocument, slugify_ascii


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

    def _read_opt(rel: str) -> str:
        p = root / rel
        return p.read_text(encoding="utf-8") if p.is_file() else ""

    return {
        "ump_exam_logic": (root / "rules/ump_exam_logic.md").read_text(encoding="utf-8"),
        "closed_world_policy": (root / "rules/closed_world_policy.md").read_text(encoding="utf-8"),
        "slide_notes_logic": _read_opt("rules/slide_notes_logic.md"),
        "verified_sources": (root / "rules/verified_sources.yaml").read_text(encoding="utf-8"),
        "extract_slide_notes": _read_opt("rules/prompts/extract_slide_notes.md"),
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
    deck_name: str | None = None,
) -> Path:
    """
    Chế độ Hybrid 1 (Không tốn phí API): đóng gói toàn bộ luật UMP, chính sách đóng nguồn,
    danh mục nguồn chính thống và dữ liệu Notion/Slide đã parse thành 1 tệp Markdown chỉ dẫn sẵn sàng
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

    id_source = deck_name or doc.module_tag
    id_prefix = build_card_id_prefix(id_source)
    header_meta = (
        f"# GÓI NGỮ CẢNH BIÊN SOẠN ANKI CHUẨN UMP — MODULE: `{doc.module_tag}`\n\n"
        f"- **Loại nguồn:** `{getattr(doc, 'source_kind', 'notion')}` (`{doc.source_file}`)\n"
        f"- **Định dạng thẻ bắt buộc:** `{card_type}` (tôn trọng cứng, không tự ý đổi loại thẻ theo mức độ tư duy)\n"
        f"- **Tiền tố `id` thẻ:** `{id_prefix}_001`, `{id_prefix}_002`, ..."
    )

    blocks = [
        header_meta,
        rules["ump_exam_logic"],
        rules["closed_world_policy"],
    ]
    if getattr(doc, "source_kind", "notion") == "slide_pdf" and rules["slide_notes_logic"]:
        blocks.append(rules["slide_notes_logic"])
        if rules["extract_slide_notes"]:
            blocks.append(rules["extract_slide_notes"])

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
            "## NỘI DUNG NGUỒN ĐÃ TIỀN XỬ LÝ (NGUỒN ĐÓNG)\n\n"
            + "\n\n---\n\n".join(sections_md),
        ]
    )

    pack_content = "\n\n---\n\n".join(blocks)

    safe_mod = slugify_ascii(doc.module_tag, max_len=40)
    prompt_path = out / f"agent_prompt_pack_{safe_mod}.md"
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


def _norm_breadcrumb(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _find_best_chunk_index(aku, chunks: list[list]) -> int:
    if not chunks:
        return 0
    aku_slide = getattr(aku, "slide_number", None)
    if aku_slide is not None:
        for idx, sec_chunk in enumerate(chunks):
            if any(getattr(s, "slide_number", None) == aku_slide for s in sec_chunk):
                return idx

    aku_bc = _norm_breadcrumb(aku.section_breadcrumb)
    for idx, sec_chunk in enumerate(chunks):
        for s in sec_chunk:
            s_bc = _norm_breadcrumb(s.breadcrumb)
            if aku_bc == s_bc or (aku_bc and s_bc and (aku_bc in s_bc or s_bc in aku_bc)):
                return idx

    # Fallback: so khớp độ trùng lặp từ khóa giữa breadcrumb của AKU và section
    aku_tokens = set(re.findall(r"[0-9a-zA-ZÀ-ỹ]+", aku_bc))
    best_idx = 0
    best_score = -1
    if aku_tokens:
        for idx, sec_chunk in enumerate(chunks):
            for s in sec_chunk:
                s_tokens = set(re.findall(r"[0-9a-zA-ZÀ-ỹ]+", _norm_breadcrumb(s.breadcrumb)))
                score = len(aku_tokens & s_tokens)
                if score > best_score:
                    best_score = score
                    best_idx = idx
    return best_idx


def _select_sections_for_akus(sections: list, akus: list) -> list:
    """Chỉ chọn các section liên quan tới danh sách AKU bị sót để tránh gửi lại toàn bộ ảnh khi retry."""
    if not sections or not akus:
        return sections
    selected: list = []
    seen_indices: set[int] = set()

    for aku in akus:
        aku_slide = getattr(aku, "slide_number", None)
        aku_bc = _norm_breadcrumb(aku.section_breadcrumb)
        matched = False
        for idx, sec in enumerate(sections):
            if aku_slide is not None and getattr(sec, "slide_number", None) == aku_slide:
                if idx not in seen_indices:
                    seen_indices.add(idx)
                    selected.append(sec)
                matched = True
                break
            s_bc = _norm_breadcrumb(sec.breadcrumb)
            if aku_bc and s_bc and (aku_bc == s_bc or aku_bc in s_bc or s_bc in aku_bc):
                if idx not in seen_indices:
                    seen_indices.add(idx)
                    selected.append(sec)
                matched = True
                break
        if not matched:
            best_idx = _find_best_chunk_index(aku, [[s] for s in sections])
            if best_idx not in seen_indices:
                seen_indices.add(best_idx)
                selected.append(sections[best_idx])

    return selected or sections


class GeminiAnkiGenerator:
    """
    Chế độ Hybrid 2 (Tự động hóa hoàn toàn qua Gemini API):
    Gửi văn bản + hình ảnh Notion/Slide theo từng cụm section và ép đầu ra JSON Schema bằng Structured Outputs.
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
            "source_kind": getattr(doc, "source_kind", "notion"),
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

    def extract_slide_ir(self, doc: ParsedNotionDocument) -> SlideIRBatchResult:
        """Lớp 2 (Slide PDF): trích xuất Weighted Slide IR gồm chữ in, ghi chú tay, tín hiệu nhấn mạnh và uncertainty_flags."""
        from google.genai import types  # type: ignore

        chunks = _chunk_sections(
            doc.sections,
            max_chars=self.max_chars_per_chunk,
            max_images=min(self.max_images_per_chunk, 5),
        )
        all_slides = []

        for chunk_idx, sec_chunk in enumerate(chunks, start=1):
            payload = self._serialize_sections(doc, sec_chunk)
            prompt = "\n\n".join(
                [
                    self.rules["slide_notes_logic"],
                    self.rules["extract_slide_notes"],
                    f"Module Tag: {doc.module_tag} (Phần {chunk_idx}/{len(chunks)})",
                    "Dữ liệu slide đã tách text layer + ảnh render:\n"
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
                    response_schema=SlideIRBatchResult,
                ),
            )
            chunk_ir = SlideIRBatchResult.model_validate_json(resp.text)
            all_slides.extend(chunk_ir.slides)

        return SlideIRBatchResult(module_tag=doc.module_tag, slides=all_slides)

    def decompose_akus(
        self,
        doc: ParsedNotionDocument,
        slide_ir: SlideIRBatchResult | None = None,
    ) -> AkuDecompositionResult:
        from google.genai import types  # type: ignore

        is_slide = getattr(doc, "source_kind", "notion") == "slide_pdf"
        chunks = _chunk_sections(
            doc.sections,
            max_chars=self.max_chars_per_chunk,
            max_images=self.max_images_per_chunk,
        )
        ir_by_slide = {s.slide_number: s for s in slide_ir.slides} if slide_ir else {}
        all_akus = []
        aku_seq = 1

        for chunk_idx, sec_chunk in enumerate(chunks, start=1):
            payload = self._serialize_sections(doc, sec_chunk)
            parts = [
                self.rules["ump_exam_logic"],
                self.rules["closed_world_policy"],
            ]
            if is_slide and self.rules["slide_notes_logic"]:
                parts.append(self.rules["slide_notes_logic"])
            parts.append(self.rules["decompose_aku"])
            parts.append(f"Module Tag: {doc.module_tag} (Phần {chunk_idx}/{len(chunks)})")

            if ir_by_slide:
                chunk_slides = [
                    ir_by_slide[s.slide_number].model_dump()
                    for s in sec_chunk
                    if getattr(s, "slide_number", None) in ir_by_slide
                ]
                if chunk_slides:
                    parts.append(
                        "Weighted Slide IR (ưu tiên các ghi chú viết tay, highlight, khoanh tròn thành P0_special):\n"
                        + json.dumps(chunk_slides, ensure_ascii=False, indent=2)
                    )

            parts.append(
                "Dữ liệu bài học (JSON):\n"
                + json.dumps(payload, ensure_ascii=False, indent=2)
            )
            contents = self._build_multimodal_contents("\n\n".join(parts), sec_chunk)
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
        deck_name: str | None = None,
    ):
        from google.genai import types  # type: ignore

        schema_cls = McqBatchResult if card_kind == "mcq" else ClozeBatchResult
        prompt_rule = self.rules["generate_mcq"] if card_kind == "mcq" else self.rules["generate_cloze"]
        source_block = self.rules["verified_sources"] if allow_external_notes else NO_EXTERNAL_NOTES_DIRECTIVE
        is_slide = getattr(doc, "source_kind", "notion") == "slide_pdf"

        chunks = _chunk_sections(
            doc.sections,
            max_chars=self.max_chars_per_chunk,
            max_images=self.max_images_per_chunk,
        )

        # Ánh xạ AKU vào từng chunk dựa theo slide_number hoặc section_breadcrumb
        assigned_akus: list[list] = [[] for _ in chunks]
        for aku in aku_result.akus:
            if chunks:
                target_idx = _find_best_chunk_index(aku, chunks)
                assigned_akus[target_idx].append(aku)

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
            ]
            if is_slide and self.rules["slide_notes_logic"]:
                parts.append(self.rules["slide_notes_logic"])
            parts.extend(
                [
                    source_block,
                    prompt_rule,
                    f"Module Tag: {doc.module_tag}",
                ]
            )
            if extra_note:
                parts.append(extra_note)
            parts.extend(
                [
                    "Danh sách AKU bắt buộc phủ 100%:\n" + sub_aku.model_dump_json(indent=2),
                    "Văn bản nguồn (Notion/Slide):\n" + json.dumps(payload, ensure_ascii=False, indent=2),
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

        # Kiểm tra và sinh bù chỉ trên các section liên quan tới AKU bị sót (Zero-Omission Retry)
        missing_ids = [a.aku_id for a in aku_result.akus if a.aku_id not in covered_ids]
        if missing_ids:
            missing_akus = [a for a in aku_result.akus if a.aku_id in set(missing_ids)]
            retry_sections = _select_sections_for_akus(doc.sections, missing_akus)
            retry_chunks = _chunk_sections(
                retry_sections,
                max_chars=self.max_chars_per_chunk,
                max_images=self.max_images_per_chunk,
            )
            retry_assigned: list[list] = [[] for _ in retry_chunks]
            for aku in missing_akus:
                if retry_chunks:
                    retry_assigned[_find_best_chunk_index(aku, retry_chunks)].append(aku)
            for r_sec_chunk, r_akus in zip(retry_chunks, retry_assigned):
                if not r_akus:
                    continue
                r_ids = [a.aku_id for a in r_akus]
                retry_note = (
                    f"CẢNH BÁO ZERO-OMISSION: Các AKU sau chưa được phủ, BẮT BUỘC phải sinh đủ thẻ cho chúng: {r_ids}"
                )
                batch_retry = _call_batch(r_sec_chunk, r_akus, extra_note=retry_note)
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
