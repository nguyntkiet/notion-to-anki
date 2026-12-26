from __future__ import annotations

import re
from pathlib import Path
from typing import Sequence

from schemas.models import (
    CLOZE_COLUMNS,
    CLOZE_NOTETYPE,
    MCQ_COLUMNS,
    MCQ_NOTETYPE,
    ClozeCardKiet,
    McqCardKiet,
)


def sanitize_tsv_cell(value: str) -> str:
    """
    Làm sạch ô dữ liệu để tuyệt đối không vỡ cấu trúc TSV khi nhập vào Anki:
    - Chuyển mọi xuống dòng thô (\r\n, \n, \r) thành thẻ <br>
    - Thay ký tự Tab (\t) lạc trong nội dung thành khoảng trắng
    """
    if not value:
        return ""
    cleaned = value.replace("\r\n", "<br>").replace("\n", "<br>").replace("\r", "<br>")
    cleaned = cleaned.replace("\t", " ")
    # Tránh chuỗi <br> thừa ở đầu/cuối ô
    cleaned = re.sub(r"^(<br>)+|(<br>)+$", "", cleaned).strip()
    return cleaned


def _build_anki_headers(notetype: str, columns: list[str]) -> list[str]:
    return [
        "#separator:tab",
        "#html:true",
        f"#notetype:{notetype}",
        "#columns:" + "\t".join(columns),
    ]


def export_cloze_tsv(cards: Sequence[ClozeCardKiet], output_path: str | Path) -> Path:
    """Xuất danh sách thẻ `Cloze card - KIET` (10 cột) ra tệp .tsv UTF-8 chuẩn Anki."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    lines = _build_anki_headers(CLOZE_NOTETYPE, CLOZE_COLUMNS)
    for card in cards:
        row_dict = card.to_ordered_dict()
        cells = [sanitize_tsv_cell(row_dict[col]) for col in CLOZE_COLUMNS]
        lines.append("\t".join(cells))

    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return out


def export_mcq_tsv(cards: Sequence[McqCardKiet], output_path: str | Path) -> Path:
    """Xuất danh sách thẻ `MCQ - KIET` (12 cột) ra tệp .tsv UTF-8 chuẩn Anki."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    lines = _build_anki_headers(MCQ_NOTETYPE, MCQ_COLUMNS)
    for card in cards:
        row_dict = card.to_ordered_dict()
        cells = [sanitize_tsv_cell(row_dict[col]) for col in MCQ_COLUMNS]
        lines.append("\t".join(cells))

    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return out


def export_anki_bundle_zip(
    tsv_paths: Sequence[str | Path],
    media_dir: str | Path | None,
    zip_path: str | Path,
) -> Path:
    """
    Đóng gói tệp .tsv (MCQ/Cloze) cùng toàn bộ ảnh trong `media_dir` vào một tệp .zip duy nhất
    để người dùng tải về và giải nén một lần trước khi nhập vào Anki.
    """
    import zipfile

    out_zip = Path(zip_path)
    out_zip.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for tsv in tsv_paths:
            tsv_p = Path(tsv)
            if tsv_p.is_file():
                zf.write(tsv_p, arcname=tsv_p.name)

        if media_dir:
            m_dir = Path(media_dir)
            if m_dir.is_dir():
                for img in sorted(m_dir.iterdir()):
                    if img.is_file():
                        zf.write(img, arcname=f"media/{img.name}")

    return out_zip
