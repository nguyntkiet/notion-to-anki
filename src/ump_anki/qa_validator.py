from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from schemas.models import (
    BLOOM_BADGE_TO_LEVEL,
    CLOZE_COLUMNS,
    CLOZE_NOTETYPE,
    CLOZE_SYNTAX_RE,
    MCQ_COLUMNS,
    MCQ_NOTETYPE,
    OPTION_PREFIX_RE,
    BloomLevel,
)

IMG_SRC_RE = re.compile(r'<img\s+[^>]*src=["\']([^"\']+)["\']', re.IGNORECASE)
EXTERNAL_MCQ_MARKER = "[Bổ sung chính thống"
EXTERNAL_CLOZE_MARKER = "[Nguồn:"
CLOZE_NUM_RE = re.compile(r"\{\{c([1-9]\d*)::")
NESTED_CLOZE_RE = re.compile(r"\{\{c[1-9]\d*::[^}]*\{\{c[1-9]\d*::")
HTML_TAG_STRIP_RE = re.compile(r"<[^>]+>")
BLOOM_BADGE_RE = re.compile(
    r"\[\s*(Ghi nhớ|Nhớ|Remember|Thông hiểu|Hiểu|Understand|Vận dụng cao|Phân tích|Analyze|Vận dụng|Apply)\s*\]",
    re.IGNORECASE,
)


def extract_bloom_level_from_text(text: str) -> BloomLevel | None:
    """Trích xuất bậc nhận thức Bloom từ nhãn `[Ghi nhớ]`, `[Thông hiểu]`, `[Vận dụng]`, `[Vận dụng cao]`."""
    if not text:
        return None
    m = BLOOM_BADGE_RE.search(text[:160])
    if not m:
        return None
    key = re.sub(r"\s+", " ", m.group(1).strip().lower())
    return BLOOM_BADGE_TO_LEVEL.get(key)

LAZY_OPTION_PATTERNS = [
    re.compile(r"^tat ca (?:cac )?(?:y|cau|phuong an|dap an)(?: tren)?(?: deu)? (?:dung|sai)$"),
    re.compile(r"^tat ca deu (?:dung|sai)$"),
    re.compile(r"^khong (?:co )?(?:dap an|cau|y|phuong an) nao dung$"),
    re.compile(r"^(?:ca )?[a-e](?:\s*(?:,|va|&|/)\s*[a-e])+(?:\s+deu)?\s+(?:dung|sai)$"),
]

UNFORMATTED_NEGATION_RE = re.compile(
    r"(?:phát biểu|câu|nhận định|ý|đáp án|yếu tố|đặc điểm|phương án)\s+nào\s+(?:sau\s+đây\s+)?(?:là\s+)?(?:không\s+đúng|không\s+phải|sai)\b"
    r"|\bngoại trừ\b"
    r"|\bkhông\s+(?:đúng|phải|thuộc)\b",
    re.IGNORECASE,
)


def _find_verified_sources_path() -> Path | None:
    candidates = [
        Path.cwd() / "rules/verified_sources.yaml",
        Path(__file__).resolve().parents[2] / "rules/verified_sources.yaml",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def load_verified_sources() -> list[str]:
    """Đọc danh mục nguồn y khoa chính thống từ `rules/verified_sources.yaml`."""
    path = _find_verified_sources_path()
    if not path:
        return []
    raw = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore

        parsed = yaml.safe_load(raw)
        items: list[str] = []

        def _walk(node) -> None:
            if isinstance(node, list):
                for el in node:
                    _walk(el)
            elif isinstance(node, dict):
                for val in node.values():
                    _walk(val)
            elif isinstance(node, str) and node.strip():
                items.append(node.strip())

        _walk(parsed)
        return items
    except ImportError:
        return [m.strip() for m in re.findall(r'"([^"]+)"', raw) if m.strip()]


def _normalize_text(text: str) -> str:
    return re.sub(r"[^0-9a-zA-ZÀ-ỹ]+", " ", text.lower()).strip()


def _strip_ascii_lower(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    norm = unicodedata.normalize("NFKD", text)
    ascii_only = norm.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", ascii_only.lower()).strip()


def _strip_citation_edition_suffix(citation: str) -> str:
    """Loại bỏ số ấn bản, năm xuất bản, số chương để lấy tên sách/tổ chức cốt lõi."""
    base = re.split(r"[\(,]", citation, maxsplit=1)[0]
    base = re.sub(r"\b\d+(?:st|nd|rd|th)?\s*(?:ed\.?|edition|ấn bản)\b", "", base, flags=re.IGNORECASE)
    base = re.sub(r"\b(?:ch\.?|chapter|chương|p\.?|trang)\s*\d+\b", "", base, flags=re.IGNORECASE)
    base = re.sub(r"\b(?:19|20)\d{2}\b", "", base)
    return _normalize_text(base)


def is_whitelisted_source(citation: str, whitelist: list[str] | None = None) -> bool:
    """Kiểm tra tên nguồn trích dẫn ngoài có thuộc danh mục trắng `verified_sources.yaml` không."""
    sources = whitelist if whitelist is not None else load_verified_sources()
    if not sources:
        return True
    cit_norm = _normalize_text(citation)
    if not cit_norm:
        return False

    cit_base = _strip_citation_edition_suffix(citation)
    cit_tokens = [t for t in cit_base.split() if len(t) >= 2]

    for entry in sources:
        entry_norm = _normalize_text(entry)
        if not entry_norm:
            continue
        if entry_norm in cit_norm:
            return True
        if cit_base and len(cit_base) >= 3 and cit_base in entry_norm:
            return True
        entry_tokens = set(entry_norm.split())
        if cit_tokens and set(cit_tokens).issubset(entry_tokens):
            if len(cit_tokens) >= 2 or (len(cit_tokens) == 1 and len(cit_tokens[0]) >= 5):
                return True
        # Hỗ trợ các cụm viết tắt có dấu "/" trong whitelist (VD: "ACC / AHA", "StatPearls / NCBI Bookshelf")
        for sub in re.split(r"\s*/\s*|\s*–\s*", entry):
            sub_norm = _normalize_text(re.sub(r"\([^)]*\)", "", sub))
            if len(sub_norm) >= 3 and sub_norm in cit_norm:
                return True
    return False


def _split_source_and_external(src_val: str) -> tuple[str, str | None]:
    """
    Tách breadcrumb nguồn và tên nguồn chính thống bổ sung (sau ` | `).
    Chỉ coi ` | ` nằm sau dấu `>` cuối cùng là bộ phân tách nguồn ngoài để tránh
    nhầm lẫn khi tiêu đề mục Notion/Slide có chứa ký tự `|`.
    """
    last_gt = src_val.rfind(" > ")
    search_start = last_gt + 3 if last_gt != -1 else 0
    tail = src_val[search_start:]
    if " | " not in tail:
        return src_val, None
    rel_idx = tail.rfind(" | ")
    split_pos = search_start + rel_idx
    return src_val[:split_pos].strip(), src_val[split_pos + 3 :].strip()


def _has_unformatted_negation(question_html: str) -> bool:
    for m in UNFORMATTED_NEGATION_RE.finditer(question_html):
        phrase = m.group(0)
        start, end = m.span()
        prefix = question_html[max(0, start - 3) : start]
        suffix = question_html[end : end + 4]
        # Hợp lệ nếu đã bọc <b>KHÔNG</b>, <b>SAI</b>, <b>NGOẠI TRỪ</b> hoặc in hoa trong <b>
        upper_bold = bool(re.search(r"<b>\s*(?:KHÔNG|SAI|NGOẠI TRỪ)\s*</b>", question_html[max(0, start - 15) : end + 15]))
        if not (prefix == "<b>" and suffix == "</b>" and phrase.isupper()) and not upper_bold:
            return True
    return False


@dataclass
class ValidationReport:
    tsv_path: str
    card_type: str
    total_rows: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    answer_distribution: dict[str, int] = field(default_factory=dict)
    bloom_distribution: dict[str, int] = field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0


def validate_tsv_file(
    tsv_path: str | Path,
    card_type: Literal["mcq", "cloze"],
    media_dir: str | Path | None = None,
    strict: bool = False,
    allow_external_notes: bool = True,
) -> ValidationReport:
    """
    Kiểm định toàn diện tệp .tsv trước khi nhập vào Anki:
    - Kiểm tra 4 dòng header chuẩn Anki
    - Kiểm tra chính xác số cột (10 cho Cloze, 12 cho MCQ)
    - Kiểm tra trùng lặp id, trùng lặp câu hỏi, trường `my note` rỗng
    - Kiểm tra cú pháp Cloze {{c1::...}}, thứ tự c1..cN và lỗi lồng cloze
    - Kiểm tra MCQ: đáp án A-E, cấm tiền tố A./B., cấm phương án lười biếng, kiểm tra từ phủ định <b>KHÔNG</b>/<b>SAI</b>/<b>NGOẠI TRỪ</b>, cân bằng độ dài và phân bố đáp án
    - Thống kê phân bố 4 bậc nhận thức Bloom (`remember`, `understand`, `apply`, `analyze`)
    - Kiểm tra khoang cách ly kiến thức ngoài & danh mục nguồn chính thống (Whitelist)
    - Kiểm tra tham chiếu ảnh <img src="..."> tồn tại trong media_dir (mức ERR nếu strict=True)
    """
    path = Path(tsv_path)
    report = ValidationReport(tsv_path=str(path), card_type=card_type)

    def _record_issue(msg: str) -> None:
        if strict:
            report.errors.append(msg)
        else:
            report.warnings.append(msg)

    if not path.exists():
        report.errors.append(f"Không tìm thấy tệp TSV: {path}")
        return report

    raw_text = path.read_text(encoding="utf-8")
    lines = [ln for ln in raw_text.splitlines() if ln.strip() != ""]

    expected_notetype = MCQ_NOTETYPE if card_type == "mcq" else CLOZE_NOTETYPE
    expected_cols = MCQ_COLUMNS if card_type == "mcq" else CLOZE_COLUMNS

    header_lines: list[str] = []
    data_lines: list[tuple[int, str]] = []
    for idx, line in enumerate(lines, start=1):
        if line.startswith("#") and not data_lines:
            header_lines.append(line)
        else:
            data_lines.append((idx, line))

    # Kiểm tra header Anki
    if "#separator:tab" not in header_lines:
        report.warnings.append("Thiếu header `#separator:tab`.")
    if "#html:true" not in header_lines:
        report.warnings.append("Thiếu header `#html:true`.")
    if f"#notetype:{expected_notetype}" not in header_lines:
        report.errors.append(f"Thiếu hoặc sai header `#notetype:{expected_notetype}`.")

    expected_col_header = "#columns:" + "\t".join(expected_cols)
    if expected_col_header not in header_lines:
        report.errors.append(
            f"Header `#columns:` không khớp chuẩn {len(expected_cols)} cột: {expected_cols}"
        )

    seen_ids: set[str] = set()
    seen_stems: dict[str, str] = {}
    media_path = Path(media_dir) if media_dir else None
    whitelist = load_verified_sources()

    for line_no, line in data_lines:
        report.total_rows += 1
        parts = line.split("\t")
        if len(parts) != len(expected_cols):
            report.errors.append(
                f"Dòng {line_no}: có {len(parts)} cột, yêu cầu đúng {len(expected_cols)} cột."
            )
            continue

        row = dict(zip(expected_cols, parts))
        card_id = row["id"].strip()
        if not card_id:
            report.errors.append(f"Dòng {line_no}: thiếu `id`.")
        elif card_id in seen_ids:
            report.errors.append(f"Dòng {line_no}: trùng lặp `id` = '{card_id}'.")
        else:
            seen_ids.add(card_id)

        if row["my note"].strip() != "":
            report.errors.append(
                f"Dòng {line_no} ({card_id}): trường `my note` phải để trống hoàn toàn."
            )

        if card_type == "cloze":
            cau_hoi = row["Cau hoi"]
            if not CLOZE_SYNTAX_RE.search(cau_hoi):
                report.errors.append(
                    f"Dòng {line_no} ({card_id}): `Cau hoi` thiếu cú pháp Cloze hợp lệ `{{{{c1::...}}}}`."
                )
            if cau_hoi.count("{{") != cau_hoi.count("}}"):
                report.errors.append(
                    f"Dòng {line_no} ({card_id}): dấu ngoặc nhọn `{{{{ }}}}` trong `Cau hoi` không cân bằng."
                )
            if NESTED_CLOZE_RE.search(cau_hoi):
                _record_issue(
                    f"Dòng {line_no} ({card_id}): phát hiện cú pháp Cloze lồng nhau (`{{{{c1::...{{{{c2::...}}}}}}}}`) dễ lỗi hiển thị trong Anki."
                )
            cloze_nums = sorted({int(n) for n in CLOZE_NUM_RE.findall(cau_hoi)})
            if cloze_nums and cloze_nums != list(range(1, cloze_nums[-1] + 1)):
                report.warnings.append(
                    f"Dòng {line_no} ({card_id}): chỉ số Cloze bị nhảy cóc ({cloze_nums}); nên đánh liên tục từ c1."
                )

            stem_norm = _normalize_text(HTML_TAG_STRIP_RE.sub(" ", cau_hoi))
            if stem_norm:
                if stem_norm in seen_stems:
                    report.warnings.append(
                        f"Dòng {line_no} ({card_id}): `Cau hoi` trùng nội dung với thẻ '{seen_stems[stem_norm]}'."
                    )
                else:
                    seen_stems[stem_norm] = card_id

            if not row["Dap an"].strip():
                report.errors.append(f"Dòng {line_no} ({card_id}): thiếu `Dap an`.")
            if not row["Source"].strip():
                report.errors.append(f"Dòng {line_no} ({card_id}): thiếu `Source`.")

            bloom = extract_bloom_level_from_text(row["Giai thich"])
            if bloom:
                report.bloom_distribution[bloom] = report.bloom_distribution.get(bloom, 0) + 1

            src_val = row["Source"].strip()
            note_val = row["note"].strip()
            _, ext_part = _split_source_and_external(src_val)
            has_ext_src = ext_part is not None
            if not allow_external_notes:
                if has_ext_src or note_val:
                    report.errors.append(
                        f"Dòng {line_no} ({card_id}): chế độ `--no-external-notes` không cho phép nguồn ngoài hoặc nội dung trong `note`."
                    )
            else:
                if has_ext_src and ext_part is not None:
                    if not is_whitelisted_source(ext_part, whitelist):
                        _record_issue(
                            f"Dòng {line_no} ({card_id}): nguồn ngoài '{ext_part}' không nằm trong whitelist `verified_sources.yaml`."
                        )
                    if not note_val or EXTERNAL_CLOZE_MARKER not in note_val:
                        _record_issue(
                            f"Dòng {line_no} ({card_id}): `Source` có nguồn ngoài nhưng `note` thiếu thẻ `{EXTERNAL_CLOZE_MARKER} ...]`."
                        )
                elif note_val:
                    if EXTERNAL_CLOZE_MARKER not in note_val:
                        _record_issue(
                            f"Dòng {line_no} ({card_id}): trường `note` có nội dung nhưng thiếu trích dẫn `{EXTERNAL_CLOZE_MARKER} ...]`."
                        )
                    _record_issue(
                        f"Dòng {line_no} ({card_id}): trường `note` có bổ sung ngoài nhưng `Source` chưa nối thêm ` | <Tên nguồn>`."
                    )

            img_field = row["Image"]
        else:
            q_val = row["Question"].strip()
            if not q_val:
                report.errors.append(f"Dòng {line_no} ({card_id}): thiếu `Question`.")
            else:
                if _has_unformatted_negation(q_val):
                    _record_issue(
                        f"Dòng {line_no} ({card_id}): câu phủ định cần in đậm viết hoa từ khóa `<b>KHÔNG</b>`, `<b>SAI</b>`, hoặc `<b>NGOẠI TRỪ</b>`."
                    )
                stem_norm = _normalize_text(HTML_TAG_STRIP_RE.sub(" ", q_val))
                if stem_norm:
                    if stem_norm in seen_stems:
                        report.warnings.append(
                            f"Dòng {line_no} ({card_id}): `Question` trùng nội dung với thẻ '{seen_stems[stem_norm]}'."
                        )
                    else:
                        seen_stems[stem_norm] = card_id

            ans = row["Correct_answer"].strip()
            if ans not in {"A", "B", "C", "D", "E"}:
                report.errors.append(
                    f"Dòng {line_no} ({card_id}): `Correct_answer` = '{ans}' không thuộc A–E."
                )
            else:
                report.answer_distribution[ans] = report.answer_distribution.get(ans, 0) + 1
                if not row[ans].strip():
                    report.errors.append(
                        f"Dòng {line_no} ({card_id}): đáp án đúng là '{ans}' nhưng ô {ans} đang rỗng."
                    )

            non_empty_opts: dict[str, str] = {}
            for opt in ("A", "B", "C", "D", "E"):
                val = row[opt].strip()
                if val and OPTION_PREFIX_RE.match(val):
                    report.errors.append(
                        f"Dòng {line_no} ({card_id}): ô `{opt}` chứa tiền tố thừa ('{val[:15]}'). Chỉ điền nội dung."
                    )
                if val:
                    non_empty_opts[opt] = val
                    opt_ascii = _strip_ascii_lower(HTML_TAG_STRIP_RE.sub(" ", val))
                    if any(pat.match(opt_ascii) for pat in LAZY_OPTION_PATTERNS):
                        _record_issue(
                            f"Dòng {line_no} ({card_id}): phương án `{opt}` dùng dạng lười biếng bị cấm ('{val}')."
                        )

            # Kiểm tra lộ đáp án do chênh lệch độ dài quá lớn giữa đáp án đúng và các nhiễu
            if ans in non_empty_opts and len(non_empty_opts) >= 3:
                corr_len = len(HTML_TAG_STRIP_RE.sub("", non_empty_opts[ans]).strip())
                dist_lens = [
                    len(HTML_TAG_STRIP_RE.sub("", txt).strip())
                    for k, txt in non_empty_opts.items()
                    if k != ans
                ]
                avg_dist = sum(dist_lens) / len(dist_lens) if dist_lens else 0.0
                if avg_dist > 0 and corr_len > 2.2 * avg_dist and (corr_len - avg_dist) > 45:
                    report.warnings.append(
                        f"Dòng {line_no} ({card_id}): đáp án đúng `{ans}` dài bất thường ({corr_len} ký tự vs TB nhiễu {avg_dist:.0f}), dễ lộ đáp án."
                    )

            if not row["explanation"].strip():
                report.errors.append(f"Dòng {line_no} ({card_id}): thiếu `explanation`.")
            if not row["source"].strip():
                report.errors.append(f"Dòng {line_no} ({card_id}): thiếu `source`.")

            src_val = row["source"].strip()
            exp_val = row["explanation"]
            bloom = extract_bloom_level_from_text(exp_val)
            if bloom:
                report.bloom_distribution[bloom] = report.bloom_distribution.get(bloom, 0) + 1

            _, ext_part = _split_source_and_external(src_val)
            has_ext_src = ext_part is not None
            has_ext_block = EXTERNAL_MCQ_MARKER in exp_val
            if not allow_external_notes:
                if has_ext_src or has_ext_block or "<hr>" in exp_val.lower():
                    report.errors.append(
                        f"Dòng {line_no} ({card_id}): chế độ `--no-external-notes` không cho phép khối bổ sung ngoài hoặc `<hr>`."
                    )
            else:
                if has_ext_src and ext_part is not None:
                    if not is_whitelisted_source(ext_part, whitelist):
                        _record_issue(
                            f"Dòng {line_no} ({card_id}): nguồn ngoài '{ext_part}' không nằm trong whitelist `verified_sources.yaml`."
                        )
                    if "<hr>" not in exp_val.lower() or not has_ext_block:
                        _record_issue(
                            f"Dòng {line_no} ({card_id}): `source` có nguồn ngoài nhưng `explanation` thiếu khối cách ly `<hr>...{EXTERNAL_MCQ_MARKER}`."
                        )
                elif has_ext_block:
                    if "<hr>" not in exp_val.lower():
                        _record_issue(
                            f"Dòng {line_no} ({card_id}): `explanation` có `{EXTERNAL_MCQ_MARKER}` nhưng thiếu thẻ `<hr>` ngăn cách."
                        )
                    _record_issue(
                        f"Dòng {line_no} ({card_id}): `explanation` có bổ sung ngoài nhưng `source` chưa nối thêm ` | <Tên nguồn>`."
                    )

            img_field = row["image"]

        # Kiểm tra tệp ảnh tham chiếu
        if media_path and img_field.strip():
            for match in IMG_SRC_RE.finditer(img_field):
                img_name = match.group(1)
                if img_name.startswith(("http://", "https://", "data:")):
                    continue
                if not (media_path / img_name).exists():
                    _record_issue(
                        f"Dòng {line_no} ({card_id}): không tìm thấy tệp ảnh '{img_name}' trong '{media_path}'."
                    )

    if report.total_rows == 0:
        report.errors.append("Tệp TSV không có dòng dữ liệu thẻ nào.")
    elif card_type == "mcq" and report.total_rows >= 8:
        for opt in ("A", "B", "C", "D"):
            cnt = report.answer_distribution.get(opt, 0)
            ratio = cnt / report.total_rows
            if cnt == 0:
                report.warnings.append(
                    f"Phân bố đáp án MCQ mất cân bằng: không có câu nào chọn đáp án `{opt}` trong {report.total_rows} thẻ."
                )
            elif ratio > 0.45:
                report.warnings.append(
                    f"Phân bố đáp án MCQ lệch về `{opt}` ({cnt}/{report.total_rows} = {ratio:.0%})."
                )

    return report


def check_aku_coverage(
    aku_json_path: str | Path,
    covered_ids: list[str],
    slide_ir_path: str | Path | None = None,
) -> dict:
    """Đối chiếu tỷ lệ phủ Đơn vị Kiến thức Nguyên tử (Zero-Omission + P0_special + Ghi chú tay + Bloom + Clicker)."""
    data = json.loads(Path(aku_json_path).read_text(encoding="utf-8"))
    akus = data.get("akus", [])
    all_ids = [item["aku_id"] for item in akus]
    covered_set = set(covered_ids)
    missing = [aid for aid in all_ids if aid not in covered_set]
    total = len(all_ids)
    coverage_pct = round((total - len(missing)) / total * 100, 2) if total else 100.0

    p0_ids = [item["aku_id"] for item in akus if item.get("salience_tier") == "P0_special"]
    p0_missing = [aid for aid in p0_ids if aid not in covered_set]

    hw_ids = [
        item["aku_id"]
        for item in akus
        if item.get("origin") in ("handwritten", "combined")
    ]
    hw_missing = [aid for aid in hw_ids if aid not in covered_set]

    clicker_ids = [item["aku_id"] for item in akus if item.get("is_clicker_anchor")]
    cross_slide_ids = [item["aku_id"] for item in akus if item.get("cross_slide_refs")]

    bloom_counts: dict[str, int] = {"remember": 0, "understand": 0, "apply": 0, "analyze": 0}
    for item in akus:
        targets = item.get("target_bloom_levels") or [item.get("bloom_level") or "remember"]
        for lv in targets:
            if lv in bloom_counts:
                bloom_counts[lv] += 1

    uncertainty_flags: list[dict] = []
    for item in akus:
        if item.get("uncertainty_note"):
            uncertainty_flags.append(
                {
                    "aku_id": item["aku_id"],
                    "slide_number": item.get("slide_number"),
                    "note": item["uncertainty_note"],
                }
            )
    if slide_ir_path and Path(slide_ir_path).is_file():
        ir_data = json.loads(Path(slide_ir_path).read_text(encoding="utf-8"))
        for sl in ir_data.get("slides", []):
            for fl in sl.get("uncertainty_flags", []):
                uncertainty_flags.append(fl)

    return {
        "total_akus": total,
        "covered_count": total - len(missing),
        "missing_count": len(missing),
        "coverage_percent": coverage_pct,
        "missing_aku_ids": missing,
        "p0_total": len(p0_ids),
        "p0_covered": len(p0_ids) - len(p0_missing),
        "p0_missing_ids": p0_missing,
        "handwritten_total": len(hw_ids),
        "handwritten_covered": len(hw_ids) - len(hw_missing),
        "handwritten_missing_ids": hw_missing,
        "clicker_anchor_total": len(clicker_ids),
        "cross_slide_total": len(cross_slide_ids),
        "aku_bloom_targets": bloom_counts,
        "uncertainty_count": len(uncertainty_flags),
        "uncertainty_flags": uncertainty_flags,
    }


def build_aku_checkpoint_report(
    aku_json_path: str | Path,
    output_path: str | Path,
    slide_ir_path: str | Path | None = None,
) -> Path:
    """
    Tạo báo cáo Checkpoint duyệt nhanh các mục mờ (`uncertainty_flags`), phân bố 4 bậc nhận thức Bloom,
    câu Clicker gốc và chi tiết đặc biệt (`P0_special`) trước khi sinh hàng loạt thẻ Anki.
    """
    aku_data = json.loads(Path(aku_json_path).read_text(encoding="utf-8"))
    akus = aku_data.get("akus", [])
    module_tag = aku_data.get("module_tag", "UMP")

    ir_flags: list[dict] = []
    if slide_ir_path and Path(slide_ir_path).is_file():
        ir_data = json.loads(Path(slide_ir_path).read_text(encoding="utf-8"))
        for sl in ir_data.get("slides", []):
            for fl in sl.get("uncertainty_flags", []):
                ir_flags.append(fl)

    p0_akus = [a for a in akus if a.get("salience_tier") == "P0_special"]
    hw_akus = [a for a in akus if a.get("origin") in ("handwritten", "combined")]
    clicker_akus = [a for a in akus if a.get("is_clicker_anchor")]
    cross_akus = [a for a in akus if a.get("cross_slide_refs")]
    aku_uncertainties = [a for a in akus if a.get("uncertainty_note")]

    bloom_counts: dict[str, int] = {"remember": 0, "understand": 0, "apply": 0, "analyze": 0}
    for a in akus:
        for lv in a.get("target_bloom_levels") or [a.get("bloom_level") or "remember"]:
            if lv in bloom_counts:
                bloom_counts[lv] += 1

    lines = [
        f"# CHECKPOINT RÀ SOÁT TRƯỚC KHI SINH THẺ — MODULE `{module_tag}`",
        "",
        "## 1. Thống kê tổng quan & Thang nhận thức Bloom",
        f"- **Tổng số AKU:** {len(akus)}",
        f"- **Chi tiết đặc biệt (`P0_special`):** {len(p0_akus)}",
        f"- **AKU có nguồn từ ghi chú viết tay (`handwritten` / `combined`):** {len(hw_akus)}",
        f"- **Câu Clicker của giảng viên (`is_clicker_anchor`):** {len(clicker_akus)}",
        f"- **AKU tổng hợp xuyên nhiều slide (`cross_slide_refs`):** {len(cross_akus)}",
        f"- **Điểm cần xác nhận (`uncertainty_flags`):** {len(ir_flags) + len(aku_uncertainties)}",
        "- **Mục tiêu phủ 4 bậc Bloom:** "
        f"Ghi nhớ=`{bloom_counts['remember']}`, "
        f"Thông hiểu=`{bloom_counts['understand']}`, "
        f"Vận dụng=`{bloom_counts['apply']}`, "
        f"Vận dụng cao=`{bloom_counts['analyze']}`",
        "",
        "## 2. Danh sách điểm mờ / cần xác nhận (`uncertainty_flags`)",
    ]

    if not ir_flags and not aku_uncertainties:
        lines.append("- Không phát hiện chữ mờ hoặc ký hiệu mơ hồ nào.")
    else:
        for fl in ir_flags:
            lines.append(
                f"- **Slide {fl.get('slide_number', '?')}** ({fl.get('raw_region', '')}): "
                f"`{fl.get('ambiguous_text', '')}` — *Gợi ý:* {fl.get('resolution_hint', '')}"
            )
        for a in aku_uncertainties:
            lines.append(
                f"- **{a['aku_id']}** (Slide {a.get('slide_number', '?')}): {a.get('uncertainty_note', '')}"
            )

    lines.extend(["", "## 3. Chi tiết đặc biệt (`P0_special` & `Clicker`) cần bao phủ kỹ"])
    if not p0_akus:
        lines.append("- Chưa có AKU nào được gắn nhãn `P0_special`.")
    else:
        for a in p0_akus:
            tags = ", ".join(a.get("detail_tags") or [])
            blooms = ", ".join(a.get("target_bloom_levels") or [a.get("bloom_level") or "remember"])
            cross = f" | cross={a['cross_slide_refs']}" if a.get("cross_slide_refs") else ""
            clicker = " | CLICKER" if a.get("is_clicker_anchor") else ""
            slide_lbl = f"Slide {a['slide_number']}" if a.get("slide_number") else a.get("section_breadcrumb", "")
            lines.append(
                f"- **{a['aku_id']}** [{slide_lbl}{cross}{clicker} | bloom=`{blooms}` | origin=`{a.get('origin') or 'text'}` | tags=`{tags}`]: "
                f"{a.get('fact_summary', '')}"
            )

    lines.extend(
        [
            "",
            "## 4. Hướng dẫn bước tiếp theo",
            "- Nếu có chữ viết tay đọc chưa đúng trong `uncertainty_flags`, hãy chỉnh trực tiếp trong `"
            + Path(aku_json_path).name
            + "`.",
            "- Sau khi xác nhận xong, chạy lại lệnh sinh thẻ từ tệp AKU đã duyệt:",
            f"  ```bash\n  ump-anki generate <duong_dan_nguon> --module {module_tag} --type mcq --difficulty all --from-akus {aku_json_path}\n  ```",
        ]
    )

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return out
