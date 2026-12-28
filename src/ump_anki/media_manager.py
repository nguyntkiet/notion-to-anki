from __future__ import annotations

import json
import shutil
from pathlib import Path

from .notion_parser import ParsedNotionDocument


def export_media_bundle(doc: ParsedNotionDocument, output_dir: str | Path) -> dict:
    """
    Sao chép toàn bộ hình ảnh tìm thấy từ Notion sang thư mục `<output_dir>/media/`
    với tên tệp đã chuẩn hóa để người dùng chép thẳng vào `collection.media` của Anki.
    """
    out = Path(output_dir)
    media_dir = out / "media"
    media_dir.mkdir(parents=True, exist_ok=True)

    copied: list[dict] = []
    missing: list[dict] = []
    external_urls: list[dict] = []

    for img in doc.all_images:
        record = {
            "normalized_name": img.normalized_name,
            "anki_img_tag": img.anki_img_tag,
            "decoded_ref": img.decoded_ref,
            "section_breadcrumb": img.section_breadcrumb,
        }
        if getattr(img, "is_external", False):
            external_urls.append(record)
        elif img.source_path and Path(img.source_path).exists():
            dst = media_dir / img.normalized_name
            shutil.copy2(img.source_path, dst)
            record["exported_path"] = str(dst)
            copied.append(record)
        else:
            missing.append(record)

    manifest = {
        "media_dir": str(media_dir),
        "total_referenced": len(doc.all_images) - len(external_urls),
        "copied_count": len(copied),
        "missing_count": len(missing),
        "external_count": len(external_urls),
        "copied": copied,
        "missing": missing,
        "external_urls": external_urls,
    }
    (out / "media_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest
