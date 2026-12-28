from __future__ import annotations

import hashlib
import re
import tempfile
import unicodedata
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import unquote

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(((?:[^()\n]|\([^()\n]*\))+)\)")
HTML_IMG_RE = re.compile(r'<img\s+[^>]*src=["\']([^"\']+)["\'][^>]*>', re.IGNORECASE)
NOTION_UUID_SUFFIX_RE = re.compile(r"\s+[0-9a-fA-F]{32}$")
CODE_FENCE_RE = re.compile(r"^\s*```")
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}


def _clean_md_image_target(raw_target: str) -> str:
    """Tách bỏ phần title tùy chọn ('...' hoặc \"...\") và dấu <...> bọc quanh đường dẫn ảnh."""
    target = raw_target.strip()
    title_match = re.match(r'^(.+?)\s+(?:"[^"]*"|\'[^\']*\')\s*$', target)
    if title_match:
        target = title_match.group(1).strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    return target


@dataclass
class ParsedImage:
    original_ref: str
    decoded_ref: str
    alt_text: str
    source_path: str | None
    normalized_name: str
    anki_img_tag: str
    section_breadcrumb: str
    is_external: bool = False


@dataclass
class ParsedSection:
    breadcrumb: str
    heading_level: int
    heading_title: str
    content: str
    images: list[ParsedImage] = field(default_factory=list)
    slide_number: int | None = None


@dataclass
class ParsedNotionDocument:
    source_file: str
    module_tag: str
    sections: list[ParsedSection]
    all_images: list[ParsedImage]
    temp_extract_dir: str | None = None
    source_kind: str = "notion"

    def to_serializable_dict(self) -> dict:
        data = asdict(self)
        data.pop("temp_extract_dir", None)
        return data


def slugify_ascii(text: str, max_len: int = 48) -> str:
    """Chuyển chuỗi tiếng Việt có dấu sang ASCII an toàn cho tên tệp media Anki."""
    text = text.replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFKD", text)
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", ascii_only).strip("_").lower()
    return (cleaned[:max_len] or "item").strip("_")


def clean_notion_filename(filename: str) -> str:
    """Loại bỏ chuỗi UUID 32 ký tự hex mà Notion tự gắn vào cuối tên tệp .md."""
    p = Path(filename)
    cleaned_stem = NOTION_UUID_SUFFIX_RE.sub("", p.stem).strip()
    return f"{cleaned_stem}{p.suffix}"


def convert_notion_latex_to_anki_mathjax(text: str) -> str:
    """
    Chuyển đổi công thức LaTeX trong Notion ($...$ và $$...$$) sang cú pháp MathJax chuẩn Anki
    (\\(...\\) và \\[...\\]) mà không ảnh hưởng tới khối code fence hoặc ký hiệu tiền tệ ($50, $50-$100).
    """
    lines = text.splitlines()
    out_lines: list[str] = []
    in_code_block = False
    buffer: list[str] = []

    def flush_buffer() -> None:
        if not buffer:
            return
        chunk = "\n".join(buffer)
        buffer.clear()

        inline_codes: list[str] = []

        def _stash_code(m: re.Match) -> str:
            inline_codes.append(m.group(0))
            return f"@@INLINECODE_{len(inline_codes) - 1}@@"

        chunk = re.sub(r"`[^`]+`", _stash_code, chunk)
        chunk = chunk.replace(r"\$", "@@ESCAPED_DOLLAR@@")

        # Chuyển display math $$...$$ -> \[...\]
        chunk = re.sub(
            r"\$\$(.+?)\$\$",
            lambda m: r"\[" + m.group(1).strip() + r"\]",
            chunk,
            flags=re.DOTALL,
        )

        # Chuyển inline math $...$ -> \(...\), giữ nguyên giá/khoảng tiền tệ ($50, $50-$100, $50 đến $100)
        def _replace_inline(m: re.Match) -> str:
            inner = m.group(1)
            is_currency_range = bool(re.match(r"^\d[\d,\.]*\s*[-–—]?$", inner))
            is_currency_prose = bool(
                re.match(r"^\d[\d,\.]*\s+\S", inner)
                and not any(c in inner for c in r"\^_={}<>+-*/")
            )
            if is_currency_range or is_currency_prose:
                return m.group(0)
            return r"\(" + inner + r"\)"

        chunk = re.sub(r"(?<!\$)\$(?!\s)([^\$\n]+?)(?<!\s)\$(?!\$)", _replace_inline, chunk)

        chunk = chunk.replace("@@ESCAPED_DOLLAR@@", r"\$")
        for idx, code_str in enumerate(inline_codes):
            chunk = chunk.replace(f"@@INLINECODE_{idx}@@", code_str)

        out_lines.append(chunk)

    for line in lines:
        if CODE_FENCE_RE.match(line):
            flush_buffer()
            in_code_block = not in_code_block
            out_lines.append(line)
        elif in_code_block:
            out_lines.append(line)
        else:
            buffer.append(line)

    flush_buffer()
    return "\n".join(out_lines)


def _normalize_image_name(
    module_tag: str, index: int, decoded_ref: str, resolved_path: Path | None
) -> str:
    p = Path(decoded_ref)
    ext = p.suffix.lower() if p.suffix else ".png"
    stem_slug = slugify_ascii(p.stem, max_len=36)
    mod_slug = slugify_ascii(module_tag, max_len=20)
    hash_input = str(resolved_path) if resolved_path else decoded_ref
    short_hash = hashlib.sha1(hash_input.encode("utf-8")).hexdigest()[:6]
    return f"ump_{mod_slug}_{index:02d}_{stem_slug}_{short_hash}{ext}"


def _resolve_image_path(md_dir: Path, root_dir: Path, raw_ref: str) -> tuple[str, Path | None, bool]:
    decoded = unquote(raw_ref).strip()
    if decoded.startswith(("http://", "https://", "data:")):
        return decoded, None, True

    candidate = (md_dir / decoded).resolve()
    if candidate.exists() and candidate.is_file():
        return decoded, candidate, False

    target_name_nfc = unicodedata.normalize("NFC", Path(decoded).name)
    for found in root_dir.rglob("*"):
        if found.is_file() and unicodedata.normalize("NFC", found.name) == target_name_nfc:
            return decoded, found.resolve(), False

    return decoded, None, False


def _collect_image_files(root: Path) -> list[Path]:
    return sorted(
        p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )


def _extract_input_root(input_path: Path) -> tuple[list[Path], list[Path], Path, str | None]:
    if not input_path.exists():
        raise FileNotFoundError(f"Không tìm thấy đường dẫn đầu vào: {input_path}")

    if input_path.is_file() and input_path.suffix.lower() == ".zip":
        tmp_dir = tempfile.mkdtemp(prefix="ump_notion_")
        with zipfile.ZipFile(input_path, "r") as zf:
            zf.extractall(tmp_dir)
        tmp_path = Path(tmp_dir)
        for nz in list(tmp_path.glob("*.zip")):
            with zipfile.ZipFile(nz, "r") as zf2:
                zf2.extractall(tmp_path)
        md_files = sorted(tmp_path.rglob("*.md"))
        img_files = _collect_image_files(tmp_path)
        if not md_files and not img_files:
            raise ValueError(f"Tệp ZIP không chứa tệp .md hoặc hình ảnh nào: {input_path}")
        return md_files, img_files, tmp_path, tmp_dir

    if input_path.is_dir():
        md_files = sorted(input_path.rglob("*.md"))
        img_files = _collect_image_files(input_path)
        if not md_files and not img_files:
            raise ValueError(f"Thư mục không chứa tệp .md hoặc hình ảnh nào: {input_path}")
        return md_files, img_files, input_path, None

    if input_path.is_file() and input_path.suffix.lower() == ".md":
        return [input_path], [], input_path.parent, None

    if input_path.is_file() and input_path.suffix.lower() in IMAGE_EXTENSIONS:
        return [], [input_path], input_path.parent, None

    raise ValueError(
        f"Định dạng đầu vào không được hỗ trợ: {input_path}. Hãy dùng tệp .md, tệp .pdf slide, tệp ảnh (.png/.jpg/...), thư mục, hoặc tệp .zip xuất từ Notion."
    )


def parse_notion_export(input_path: str | Path, module_tag: str = "UMP") -> ParsedNotionDocument:
    """Phân tích gói Notion Markdown + ảnh, ảnh rời, hoặc slide PDF thành cây ngữ cảnh phân cấp không mất dữ liệu."""
    src = Path(input_path)
    if src.is_file() and src.suffix.lower() == ".pdf":
        from .slide_parser import parse_slide_pdf

        return parse_slide_pdf(src, module_tag=module_tag)

    md_files, standalone_images, root_dir, temp_dir = _extract_input_root(src)

    sections: list[ParsedSection] = []
    all_images: list[ParsedImage] = []
    img_counter = 0

    if not md_files and standalone_images:
        for idx, img_path in enumerate(standalone_images, start=1):
            clean_img_name = clean_notion_filename(img_path.name)
            resolved = img_path.resolve()
            img_counter += 1
            norm_name = _normalize_image_name(module_tag, img_counter, clean_img_name, resolved)
            img_tag = f'<img src="{norm_name}">'
            breadcrumb = (
                f"{clean_img_name}"
                if len(standalone_images) == 1
                else f"{src.name} > Hình ảnh {idx}: {clean_img_name}"
            )
            parsed_img = ParsedImage(
                original_ref=img_path.name,
                decoded_ref=clean_img_name,
                alt_text=Path(clean_img_name).stem,
                source_path=str(resolved),
                normalized_name=norm_name,
                anki_img_tag=img_tag,
                section_breadcrumb=breadcrumb,
            )
            all_images.append(parsed_img)
            sections.append(
                ParsedSection(
                    breadcrumb=breadcrumb,
                    heading_level=1,
                    heading_title=Path(clean_img_name).stem,
                    content=f"[HÌNH ẢNH: {norm_name} | alt='{parsed_img.alt_text}' | tag={img_tag}]",
                    images=[parsed_img],
                )
            )
        return ParsedNotionDocument(
            source_file=str(src.name),
            module_tag=module_tag,
            sections=sections,
            all_images=all_images,
            temp_extract_dir=temp_dir,
        )

    for md_file in md_files:
        clean_doc_name = clean_notion_filename(md_file.name)
        raw_text = md_file.read_text(encoding="utf-8-sig")
        converted_text = convert_notion_latex_to_anki_mathjax(raw_text)

        heading_stack: list[tuple[int, str]] = []
        current_level = 0
        current_title = Path(clean_doc_name).stem
        current_breadcrumb = clean_doc_name
        current_lines: list[str] = []
        current_images: list[ParsedImage] = []

        def commit_section() -> None:
            body = "\n".join(current_lines).strip()
            if body or current_images:
                sections.append(
                    ParsedSection(
                        breadcrumb=current_breadcrumb,
                        heading_level=current_level,
                        heading_title=current_title,
                        content=body,
                        images=list(current_images),
                    )
                )
            current_lines.clear()
            current_images.clear()

        in_code = False
        for line in converted_text.splitlines():
            if CODE_FENCE_RE.match(line):
                in_code = not in_code
                current_lines.append(line)
                continue

            if not in_code:
                h_match = HEADING_RE.match(line)
                if h_match:
                    commit_section()
                    level = len(h_match.group(1))
                    title = h_match.group(2).strip()
                    while heading_stack and heading_stack[-1][0] >= level:
                        heading_stack.pop()
                    heading_stack.append((level, title))
                    current_level = level
                    current_title = title
                    current_breadcrumb = " > ".join(
                        [clean_doc_name] + [h[1] for h in heading_stack]
                    )
                    continue

            def _handle_md_img(m: re.Match) -> str:
                nonlocal img_counter
                alt_text = m.group(1).strip()
                raw_ref = _clean_md_image_target(m.group(2))
                decoded_ref, resolved, is_ext = _resolve_image_path(md_file.parent, root_dir, raw_ref)
                if is_ext:
                    img_tag = f'<img src="{decoded_ref}">'
                    parsed_img = ParsedImage(
                        original_ref=raw_ref,
                        decoded_ref=decoded_ref,
                        alt_text=alt_text,
                        source_path=None,
                        normalized_name=decoded_ref,
                        anki_img_tag=img_tag,
                        section_breadcrumb=current_breadcrumb,
                        is_external=True,
                    )
                    current_images.append(parsed_img)
                    all_images.append(parsed_img)
                    return f"[HÌNH ẢNH URL: {decoded_ref} | alt='{alt_text}' | tag={img_tag}]"

                img_counter += 1
                norm_name = _normalize_image_name(module_tag, img_counter, decoded_ref, resolved)
                img_tag = f'<img src="{norm_name}">'
                parsed_img = ParsedImage(
                    original_ref=raw_ref,
                    decoded_ref=decoded_ref,
                    alt_text=alt_text,
                    source_path=str(resolved) if resolved else None,
                    normalized_name=norm_name,
                    anki_img_tag=img_tag,
                    section_breadcrumb=current_breadcrumb,
                    is_external=False,
                )
                current_images.append(parsed_img)
                all_images.append(parsed_img)
                return f"[HÌNH ẢNH: {norm_name} | alt='{alt_text}' | tag={img_tag}]"

            processed_line = MD_IMAGE_RE.sub(_handle_md_img, line)

            def _handle_html_img(m: re.Match) -> str:
                nonlocal img_counter
                raw_ref = m.group(1).strip()
                decoded_ref, resolved, is_ext = _resolve_image_path(md_file.parent, root_dir, raw_ref)
                if is_ext:
                    img_tag = f'<img src="{decoded_ref}">'
                    parsed_img = ParsedImage(
                        original_ref=raw_ref,
                        decoded_ref=decoded_ref,
                        alt_text="",
                        source_path=None,
                        normalized_name=decoded_ref,
                        anki_img_tag=img_tag,
                        section_breadcrumb=current_breadcrumb,
                        is_external=True,
                    )
                    current_images.append(parsed_img)
                    all_images.append(parsed_img)
                    return f"[HÌNH ẢNH URL: {decoded_ref} | tag={img_tag}]"

                img_counter += 1
                norm_name = _normalize_image_name(module_tag, img_counter, decoded_ref, resolved)
                img_tag = f'<img src="{norm_name}">'
                parsed_img = ParsedImage(
                    original_ref=raw_ref,
                    decoded_ref=decoded_ref,
                    alt_text="",
                    source_path=str(resolved) if resolved else None,
                    normalized_name=norm_name,
                    anki_img_tag=img_tag,
                    section_breadcrumb=current_breadcrumb,
                    is_external=False,
                )
                current_images.append(parsed_img)
                all_images.append(parsed_img)
                return f"[HÌNH ẢNH: {norm_name} | tag={img_tag}]"

            if "<img" in processed_line.lower() and "[HÌNH ẢNH" not in processed_line:
                processed_line = HTML_IMG_RE.sub(_handle_html_img, processed_line)

            current_lines.append(processed_line)

        commit_section()

    return ParsedNotionDocument(
        source_file=str(src.name),
        module_tag=module_tag,
        sections=sections,
        all_images=all_images,
        temp_extract_dir=temp_dir,
    )
