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
) -> ValidationReport:
    """
    Kiểm định toàn diện tệp .tsv trước khi nhập vào Anki:
    - Kiểm tra 4 dòng header chuẩn Anki
    - Kiểm tra chính xác số cột (10 cho Cloze, 12 cho MCQ)
    - Kiểm tra trùng lặp id, trường `my note` rỗng
    - Kiểm tra cú pháp Cloze {{c1::...}} hoặc tính hợp lệ đáp án MCQ & không có tiền tố A./B.
    - Kiểm tra tham chiếu ảnh <img src="..."> tồn tại trong media_dir (nếu truyền vào)
    """
    path = Path(tsv_path)
    report = ValidationReport(tsv_path=str(path), card_type=card_type)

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
            img_field = row["image"]

        # Kiểm tra tệp ảnh tham chiếu
        if media_path and img_field.strip():
            for match in IMG_SRC_RE.finditer(img_field):
                img_name = match.group(1)
                if not (media_path / img_name).exists():
                    report.warnings.append(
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
