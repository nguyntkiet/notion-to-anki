from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

from .notion_parser import (
    ParsedImage,
    ParsedNotionDocument,
    ParsedSection,
    clean_notion_filename,
    convert_notion_latex_to_anki_mathjax,
    slugify_ascii,
)


def _normalize_slide_image_name(module_tag: str, page_num: int, source_pdf_name: str) -> str:
    mod_slug = slugify_ascii(module_tag, max_len=20)
    pdf_slug = slugify_ascii(Path(source_pdf_name).stem, max_len=24)
    short_hash = hashlib.sha1(f"{source_pdf_name}:{page_num}".encode("utf-8")).hexdigest()[:6]
    return f"ump_{mod_slug}_s{page_num:02d}_{pdf_slug}_{short_hash}.png"


def _detect_slide_role_hint(idx: int, total_pages: int, title: str, text: str) -> str:
    import unicodedata

    combined = unicodedata.normalize("NFC", f"{title}\n{text}").lower()
    ascii_slug = slugify_ascii(combined, max_len=240)
    if "clicker" in combined or "câu hỏi lượng giá" in combined or "cau_hoi_luong_gia" in ascii_slug:
        return "clicker_question"
    if (
        "mục tiêu học tập" in combined
        or "muc_tieu_hoc_tap" in ascii_slug
        or "learning objective" in combined
    ):
        return "learning_objectives"
    if (
        "thông điệp quan trọng" in combined
        or "thong_diep_quan_trong" in ascii_slug
        or "take-home" in combined
        or "kết luận chung" in combined
    ):
        return "take_home_summary"
    non_num_chars = len("".join(ch for ch in text if not ch.isdigit() and not ch.isspace()))
    if non_num_chars == 0 and total_pages >= 10 and idx > int(total_pages * 0.85):
        return "supplemental_appendix"
    if non_num_chars <= 40:
        return "visual_diagram_only"
    return "content"


def parse_slide_pdf(
    pdf_path: str | Path,
    module_tag: str = "UMP",
    dpi: int = 140,
) -> ParsedNotionDocument:
    """
    Lớp 1 (Slide + Ghi chú viết tay):
    - Trích xuất text layer và PDF annotations (nếu có) trên từng trang.
    - Nhận diện gợi ý vai trò slide đặc thù UMP (Mục tiêu, Clicker, Thông điệp quan trọng, Sơ đồ hình, Phụ lục).
    - Render từng trang PDF thành ảnh PNG để đọc toàn bộ ghi chú viết tay, highlight,
      khoanh tròn và sơ đồ (kể cả khi đã bị flatten từ GoodNotes/Notability).
    Trả về `ParsedNotionDocument` tương thích hoàn toàn với quy trình prepare/generate.
    """
    try:
        import pymupdf  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Chưa cài đặt `pymupdf` để đọc slide PDF. Hãy chạy: pip install pymupdf"
        ) from exc

    src = Path(pdf_path)
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"Không tìm thấy tệp PDF slide: {src}")

    clean_pdf_name = clean_notion_filename(src.name)
    tmp_dir = tempfile.mkdtemp(prefix="ump_slides_")
    tmp_path = Path(tmp_dir)

    sections: list[ParsedSection] = []
    all_images: list[ParsedImage] = []

    doc = pymupdf.open(str(src))
    try:
        total_pages = len(doc)
        for idx, page in enumerate(doc, start=1):
            raw_text = (page.get_text("text") or "").strip()
            converted_text = convert_notion_latex_to_anki_mathjax(raw_text) if raw_text else ""

            annot_texts: list[str] = []
            try:
                for annot in page.annots() or []:
                    info = annot.info or {}
                    content = (info.get("content") or "").strip()
                    if content:
                        annot_texts.append(content)
            except Exception:
                pass

            first_line = ""
            for ln in converted_text.splitlines():
                stripped = ln.strip()
                if stripped and not stripped.isdigit():
                    first_line = stripped[:80]
                    break
            slide_title = first_line or f"Slide {idx:02d}"
            role_hint = _detect_slide_role_hint(idx, total_pages, slide_title, converted_text)
            breadcrumb = f"{clean_pdf_name} > Slide {idx:02d}: {slide_title}"

            norm_name = _normalize_slide_image_name(module_tag, idx, clean_pdf_name)
            rendered_path = tmp_path / norm_name
            pix = page.get_pixmap(dpi=dpi)
            pix.save(str(rendered_path))

            img_tag = f'<img src="{norm_name}">'
            parsed_img = ParsedImage(
                original_ref=f"page_{idx}",
                decoded_ref=f"slide_{idx:02d}.png",
                alt_text=slide_title,
                source_path=str(rendered_path),
                normalized_name=norm_name,
                anki_img_tag=img_tag,
                section_breadcrumb=breadcrumb,
            )
            all_images.append(parsed_img)

            body_parts = [f"[SLIDE {idx:02d} | role_hint={role_hint} | tag={img_tag}]"]
            if converted_text:
                body_parts.append("Text layer:\n" + converted_text)
            else:
                body_parts.append("(Trang ảnh thuần không có text layer — bắt buộc đọc bằng Vision)")
            if annot_texts:
                body_parts.append("PDF Annotations:\n- " + "\n- ".join(annot_texts))

            sections.append(
                ParsedSection(
                    breadcrumb=breadcrumb,
                    heading_level=1,
                    heading_title=f"Slide {idx:02d}: {slide_title}",
                    content="\n\n".join(body_parts),
                    images=[parsed_img],
                    slide_number=idx,
                )
            )
    finally:
        doc.close()

    if not sections:
        raise ValueError(f"Tệp PDF không có trang nào: {src}")

    return ParsedNotionDocument(
        source_file=clean_pdf_name,
        module_tag=module_tag,
        sections=sections,
        all_images=all_images,
        temp_extract_dir=tmp_dir,
        source_kind="slide_pdf",
    )
