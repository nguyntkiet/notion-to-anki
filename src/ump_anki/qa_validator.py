from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from schemas.models import (
    CLOZE_COLUMNS,
    CLOZE_NOTETYPE,
    CLOZE_SYNTAX_RE,
    MCQ_COLUMNS,
    MCQ_NOTETYPE,
    OPTION_PREFIX_RE,
)

IMG_SRC_RE = re.compile(r'<img\s+[^>]*src=["\']([^"\']+)["\']', re.IGNORECASE)
EXTERNAL_MCQ_MARKER = "[Bổ sung chính thống"
EXTERNAL_CLOZE_MARKER = "[Nguồn:"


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


def is_whitelisted_source(citation: str, whitelist: list[str] | None = None) -> bool:
    """Kiểm tra tên nguồn trích dẫn ngoài có thuộc danh mục trắng `verified_sources.yaml` không."""
    sources = whitelist if whitelist is not None else load_verified_sources()
    if not sources:
        return True
    cit_norm = _normalize_text(citation)
    if not cit_norm:
        return False

    # Tách phần tên chính trước dấu ngoặc đơn hoặc dấu phẩy (VD: "Guyton and Hall (14th ed.)" -> "Guyton and Hall")
    cit_base = _normalize_text(re.split(r"[\(,]", citation, maxsplit=1)[0])

    for entry in sources:
        entry_norm = _normalize_text(entry)
        if not entry_norm:
            continue
        if entry_norm in cit_norm:
            return True
        if cit_base and len(cit_base) >= 3 and cit_base in entry_norm:
            return True
        # Hỗ trợ các cụm viết tắt có dấu "/" trong whitelist (VD: "ACC / AHA", "StatPearls / NCBI Bookshelf")
        for sub in re.split(r"\s*/\s*|\s*–\s*", entry):
            sub_norm = _normalize_text(re.sub(r"\([^)]*\)", "", sub))
            if len(sub_norm) >= 3 and sub_norm in cit_norm:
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
    - Kiểm tra trùng lặp id, trường `my note` rỗng
    - Kiểm tra cú pháp Cloze {{c1::...}} hoặc tính hợp lệ đáp án MCQ & không có tiền tố A./B.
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
            if not row["Dap an"].strip():
                report.errors.append(f"Dòng {line_no} ({card_id}): thiếu `Dap an`.")
            if not row["Source"].strip():
                report.errors.append(f"Dòng {line_no} ({card_id}): thiếu `Source`.")

            src_val = row["Source"].strip()
            note_val = row["note"].strip()
            has_ext_src = " | " in src_val
            if not allow_external_notes:
                if has_ext_src or note_val:
                    report.errors.append(
                        f"Dòng {line_no} ({card_id}): chế độ `--no-external-notes` không cho phép nguồn ngoài hoặc nội dung trong `note`."
                    )
            else:
                if has_ext_src:
                    ext_part = src_val.split(" | ", 1)[1].strip()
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
            if not row["Question"].strip():
                report.errors.append(f"Dòng {line_no} ({card_id}): thiếu `Question`.")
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
            for opt in ("A", "B", "C", "D", "E"):
                val = row[opt].strip()
                if val and OPTION_PREFIX_RE.match(val):
                    report.errors.append(
                        f"Dòng {line_no} ({card_id}): ô `{opt}` chứa tiền tố thừa ('{val[:15]}'). Chỉ điền nội dung."
                    )
            if not row["explanation"].strip():
                report.errors.append(f"Dòng {line_no} ({card_id}): thiếu `explanation`.")
            if not row["source"].strip():
                report.errors.append(f"Dòng {line_no} ({card_id}): thiếu `source`.")

            src_val = row["source"].strip()
            exp_val = row["explanation"]
            has_ext_src = " | " in src_val
            has_ext_block = EXTERNAL_MCQ_MARKER in exp_val
            if not allow_external_notes:
                if has_ext_src or has_ext_block or "<hr>" in exp_val.lower():
                    report.errors.append(
                        f"Dòng {line_no} ({card_id}): chế độ `--no-external-notes` không cho phép khối bổ sung ngoài hoặc `<hr>`."
                    )
            else:
                if has_ext_src:
                    ext_part = src_val.split(" | ", 1)[1].strip()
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
                if not (media_path / img_name).exists():
                    _record_issue(
                        f"Dòng {line_no} ({card_id}): không tìm thấy tệp ảnh '{img_name}' trong '{media_path}'."
                    )

    if report.total_rows == 0:
        report.errors.append("Tệp TSV không có dòng dữ liệu thẻ nào.")

    return report


def check_aku_coverage(aku_json_path: str | Path, covered_ids: list[str]) -> dict:
    """Đối chiếu tỷ lệ phủ Đơn vị Kiến thức Nguyên tử (Zero-Omission Check)."""
    data = json.loads(Path(aku_json_path).read_text(encoding="utf-8"))
    all_ids = [item["aku_id"] for item in data.get("akus", [])]
    covered_set = set(covered_ids)
    missing = [aid for aid in all_ids if aid not in covered_set]
    total = len(all_ids)
    coverage_pct = round((total - len(missing)) / total * 100, 2) if total else 100.0
    return {
        "total_akus": total,
        "covered_count": total - len(missing),
        "missing_count": len(missing),
        "coverage_percent": coverage_pct,
        "missing_aku_ids": missing,
    }
