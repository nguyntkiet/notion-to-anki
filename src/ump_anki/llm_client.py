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
    DifficultyMode,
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
    "- TUYỆT ĐỐI KHÔNG thêm bất kỳ kiến thức ngoài bài soạn Notion/Slide nào.\n"
    "- Với `Cloze card - KIET`: trường `note` BẮT BUỘC để chuỗi rỗng `\"\"`.\n"
    "- Với `MCQ - KIET`: trường `explanation` KHÔNG được chứa `<hr>` hay khối `[Bổ sung chính thống ...]`.\n"
    "- Trường `Source` / `source` chỉ ghi đường dẫn mục bài (`TenFile > Heading/Slide`), không nối thêm nguồn ngoài."
)

DIFFICULTY_DIRECTIVES: dict[str, str] = {
    "all": (
        "## CHẾ ĐỘ ĐỘ KHÓ: TOÀN DIỆN 4 BẬC (`--difficulty all` – Phủ kép 2 lớp)\n"
        "- **Lớp Nền (`[Ghi nhớ]` + `[Thông hiểu]`):** Phủ 100% chi tiết nền tảng, chữ viết tắt, số liệu PK/PD, ngưỡng cắt, nhãn hình và cơ chế nhân–quả 1 bước.\n"
        "- **Lớp Thi UMP (`[Vận dụng]` + `[Vận dụng cao]`):** Bắt buộc sinh thêm câu hỏi tình huống lâm sàng, Ma trận 2×2, Bẫy nửa đúng–nửa sai, Biến thể Clicker và câu tổng hợp xuyên nhiều slide cho toàn bộ các mục trọng tâm (`P0_special`, `P1_core`, Mục tiêu học tập, Thông điệp quan trọng, Clicker)."
    ),
    "foundation": (
        "## CHẾ ĐỘ ĐỘ KHÓ: NỀN TẢNG (`--difficulty foundation`)\n"
        "- Tập trung sinh câu hỏi bậc **`[Ghi nhớ]`** và **`[Thông hiểu]`** phủ sạch 100% chi tiết, bảng biểu, sơ đồ và ghi chú viết tay trong bài."
    ),
    "clinical": (
        "## CHẾ ĐỘ ĐỘ KHÓ: LÂM SÀNG CHUẨN ĐỀ UMP (`--difficulty clinical`)\n"
        "- Tập trung sinh câu hỏi bậc **`[Thông hiểu]`**, **`[Vận dụng]`** và **`[Vận dụng cao]`** theo đúng phong cách đề thi UMP (hạn chế câu hỏi nhớ máy móc đơn lẻ trừ các ngưỡng cắt/thông số cốt lõi)."
    ),
    "high_order": (
        "## CHẾ ĐỘ ĐỘ KHÓ: VẬN DỤNG & VẬN DỤNG CAO (`--difficulty high_order`)\n"
        "- Tập trung chuyên sâu vào bậc **`[Vận dụng]`** và **`[Vận dụng cao]`**: tình huống lâm sàng, đánh đổi nguy cơ – lợi ích (trade-off), Ma trận 2×2, Bẫy đối xứng nửa đúng–nửa sai, biến thể Clicker và tổng hợp xuyên nhiều slide (vẫn đảm bảo phủ đủ danh sách AKU đầu vào bằng câu hỏi tình huống/cơ chế)."
    ),
}


def build_global_lesson_map(
    doc: ParsedNotionDocument,
    slide_ir: SlideIRBatchResult | None = None,
    aku_result: AkuDecompositionResult | None = None,
) -> str:
    """
    Tạo Bản đồ Ngữ cảnh Toàn bài (Global Lesson Map) để khi xử lý từng chunk rời rạc,
    AI vẫn nắm được bức tranh tổng thể, nối được bảng tổng hợp đầu bài với các slide
    cơ chế, Clicker, Thông điệp quan trọng và slide phụ lục cuối bài.
    """
    lines: list[str] = ["## BẢN ĐỒ NGỮ CẢNH TOÀN BÀI (GLOBAL LESSON MAP – LIÊN KẾT XUYÊN MỤC/SLIDE)"]
    lines.append(f"- **Tài liệu nguồn:** `{doc.source_file}` ({len(doc.sections)} mục/slide)")

    outline_items: list[str] = []
    anchor_highlights: list[str] = []

    ir_map = {s.slide_number: s for s in slide_ir.slides} if slide_ir else {}

    for idx, sec in enumerate(doc.sections, start=1):
        s_num = getattr(sec, "slide_number", None)
        ir_item = ir_map.get(s_num) if s_num is not None else None
        role = ir_item.slide_role if ir_item else ""
        if not role:
            m = re.search(r"role_hint=([a-z_]+)", sec.content)
            role = m.group(1) if m else "content"

        role_badge = f" [{role.upper()}]" if role and role != "content" else ""
        outline_items.append(f"  - {sec.heading_title}{role_badge}")

        if role in ("learning_objectives", "take_home_summary", "clicker_question", "supplemental_appendix"):
            if ir_item and (ir_item.printed_content or ir_item.handwritten_notes):
                snippet = "; ".join(ir_item.printed_content[:4])
                hw = "; ".join(n.text for n in ir_item.handwritten_notes[:3])
                combined = f"{snippet}" + (f" | Ghi chú tay: {hw}" if hw else "")
                anchor_highlights.append(f"  - **{sec.heading_title}** ({role}): {combined[:320]}")
            else:
                raw_preview = re.sub(r"\[SLIDE[^\]]*\]|Text layer:", "", sec.content).strip()
                raw_preview = re.sub(r"\s+", " ", raw_preview)[:260]
                if raw_preview:
                    anchor_highlights.append(f"  - **{sec.heading_title}** ({role}): {raw_preview}")

    lines.append("- **Mục lục toàn bài:**\n" + "\n".join(outline_items[:80]))
    if anchor_highlights:
        lines.append(
            "- **Điểm neo toàn cục (Mục tiêu, Clicker giảng viên, Thông điệp quan trọng, Phụ lục cuối bài):**\n"
            + "\n".join(anchor_highlights[:25])
        )

    if aku_result and aku_result.akus:
        special_akus = [
            a
            for a in aku_result.akus
            if a.salience_tier == "P0_special" or a.is_clicker_anchor or a.cross_slide_refs
        ]
        if special_akus:
            aku_lines = []
            for a in special_akus[:30]:
                refs = f" (liên kết slide {a.cross_slide_refs})" if a.cross_slide_refs else ""
                aku_lines.append(f"  - `{a.aku_id}` [{a.section_breadcrumb}{refs}]: {a.fact_summary[:220]}")
            lines.append("- **Tóm tắt các AKU trọng tâm / xuyên slide của toàn bài:**\n" + "\n".join(aku_lines))

    return "\n".join(lines)


def build_agent_prompt_pack(
    doc: ParsedNotionDocument,
    card_type: Literal["mcq", "cloze", "both"],
    output_dir: str | Path,
    allow_external_notes: bool = True,
    deck_name: str | None = None,
    difficulty: DifficultyMode = "all",
) -> Path:
    """
    Chế độ Hybrid 1 (Không tốn phí API): đóng gói toàn bộ luật UMP, chính sách đóng nguồn,
    bản đồ ngữ cảnh toàn bài, chế độ độ khó 4 bậc Bloom và dữ liệu Notion/Slide đã parse
    thành 1 tệp Markdown chỉ dẫn sẵn sàng đưa cho AI Agent.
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
    diff_directive = DIFFICULTY_DIRECTIVES.get(difficulty, DIFFICULTY_DIRECTIVES["all"])
    global_map = build_global_lesson_map(doc)

    header_meta = (
        f"# GÓI NGỮ CẢNH BIÊN SOẠN ANKI CHUẨN UMP — MODULE: `{doc.module_tag}`\n\n"
        f"- **Loại nguồn:** `{getattr(doc, 'source_kind', 'notion')}` (`{doc.source_file}`)\n"
        f"- **Định dạng thẻ bắt buộc:** `{card_type}` (tôn trọng cứng, không tự ý đổi loại thẻ theo mức độ tư duy)\n"
        f"- **Chế độ bậc nhận thức:** `{difficulty}`\n"
        f"- **Tiền tố `id` thẻ:** `{id_prefix}_001`, `{id_prefix}_002`, ..."
    )

    blocks = [
        header_meta,
        diff_directive,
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
            global_map,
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
        """Lớp 2 (Slide PDF): trích xuất Weighted Slide IR gồm vai trò slide, chữ in, ghi chú tay, tín hiệu nhấn mạnh và uncertainty_flags."""
        from google.genai import types  # type: ignore

        chunks = _chunk_sections(
            doc.sections,
            max_chars=self.max_chars_per_chunk,
            max_images=min(self.max_images_per_chunk, 5),
        )
        global_map = build_global_lesson_map(doc)
        all_slides = []

        for chunk_idx, sec_chunk in enumerate(chunks, start=1):
            payload = self._serialize_sections(doc, sec_chunk)
            prompt = "\n\n".join(
                [
                    self.rules["slide_notes_logic"],
                    self.rules["extract_slide_notes"],
                    global_map,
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
        global_map = build_global_lesson_map(doc, slide_ir=slide_ir)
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
            parts.append(global_map)
            parts.append(f"Module Tag: {doc.module_tag} (Phần {chunk_idx}/{len(chunks)})")

            if ir_by_slide:
                chunk_slides = [
                    ir_by_slide[s.slide_number].model_dump()
                    for s in sec_chunk
                    if getattr(s, "slide_number", None) in ir_by_slide
                ]
                if chunk_slides:
                    parts.append(
                        "Weighted Slide IR (ưu tiên các ghi chú viết tay, highlight, khoanh tròn, Clicker, Thông điệp quan trọng thành P0_special):\n"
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
                if not aku.target_bloom_levels:
                    aku.target_bloom_levels = [aku.bloom_level]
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
        difficulty: DifficultyMode = "all",
        slide_ir: SlideIRBatchResult | None = None,
    ):
        from google.genai import types  # type: ignore

        schema_cls = McqBatchResult if card_kind == "mcq" else ClozeBatchResult
        prompt_rule = self.rules["generate_mcq"] if card_kind == "mcq" else self.rules["generate_cloze"]
        source_block = self.rules["verified_sources"] if allow_external_notes else NO_EXTERNAL_NOTES_DIRECTIVE
        diff_directive = DIFFICULTY_DIRECTIVES.get(difficulty, DIFFICULTY_DIRECTIVES["all"])
        is_slide = getattr(doc, "source_kind", "notion") == "slide_pdf"
        global_map = build_global_lesson_map(doc, slide_ir=slide_ir, aku_result=aku_result)
        sec_by_slide = {
            getattr(s, "slide_number", None): s
            for s in doc.sections
            if getattr(s, "slide_number", None) is not None
        }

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

            # Bổ sung nội dung văn bản của các slide liên kết chéo (cross_slide_refs) nằm ngoài chunk hiện tại
            chunk_slide_nums = {getattr(s, "slide_number", None) for s in sec_chunk}
            cross_ref_texts: list[str] = []
            seen_cross: set[int] = set()
            for a in akus_subset:
                for ref_num in getattr(a, "cross_slide_refs", []) or []:
                    if ref_num not in chunk_slide_nums and ref_num in sec_by_slide and ref_num not in seen_cross:
                        seen_cross.add(ref_num)
                        ref_sec = sec_by_slide[ref_num]
                        cross_ref_texts.append(f"- `{ref_sec.breadcrumb}`:\n{ref_sec.content}")

            parts = [
                diff_directive,
                self.rules["ump_exam_logic"],
                self.rules["closed_world_policy"],
            ]
            if is_slide and self.rules["slide_notes_logic"]:
                parts.append(self.rules["slide_notes_logic"])
            parts.extend(
                [
                    source_block,
                    prompt_rule,
                    global_map,
                    f"Module Tag: {doc.module_tag}",
                ]
            )
            if cross_ref_texts:
                parts.append(
                    "Ngữ cảnh bổ trợ từ các Slide liên kết chéo (`cross_slide_refs`) để dựng câu hỏi tổng hợp:\n"
                    + "\n\n".join(cross_ref_texts)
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
        difficulty: DifficultyMode = "all",
        slide_ir: SlideIRBatchResult | None = None,
    ) -> McqBatchResult:
        return self._generate_cards_chunked(
            doc,
            aku_result,
            card_kind="mcq",
            allow_external_notes=allow_external_notes,
            deck_name=deck_name,
            difficulty=difficulty,
            slide_ir=slide_ir,
        )

    def generate_cloze_cards(
        self,
        doc: ParsedNotionDocument,
        aku_result: AkuDecompositionResult,
        allow_external_notes: bool = True,
        deck_name: str | None = None,
        difficulty: DifficultyMode = "all",
        slide_ir: SlideIRBatchResult | None = None,
    ) -> ClozeBatchResult:
        return self._generate_cards_chunked(
            doc,
            aku_result,
            card_kind="cloze",
            allow_external_notes=allow_external_notes,
            deck_name=deck_name,
            difficulty=difficulty,
            slide_ir=slide_ir,
        )
