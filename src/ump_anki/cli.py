from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv() -> None:
        return None

from .apkg_exporter import export_apkg_from_tsv
from .llm_client import GeminiAnkiGenerator, build_agent_prompt_pack
from .media_manager import export_media_bundle
from .notion_parser import parse_notion_export
from .qa_validator import check_aku_coverage, validate_tsv_file
from .tsv_exporter import export_anki_bundle_zip, export_cloze_tsv, export_mcq_tsv


def cmd_prepare(args: argparse.Namespace) -> int:
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    id_source = args.deck or args.module

    doc = parse_notion_export(args.input_path, module_tag=id_source)
    try:
        parsed_json_path = out_dir / f"parsed_{args.module.lower()}.json"
        parsed_json_path.write_text(
            json.dumps(doc.to_serializable_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        manifest = export_media_bundle(doc, out_dir)
        prompt_pack = build_agent_prompt_pack(
            doc,
            args.type,
            out_dir,
            allow_external_notes=not args.no_external_notes,
        )
    finally:
        if doc.temp_extract_dir:
            shutil.rmtree(doc.temp_extract_dir, ignore_errors=True)

    print(f"[OK] Đã tiền xử lý: {doc.source_file}")
    print(f"  - Số mục ngữ cảnh (sections): {len(doc.sections)}")
    print(f"  - Ảnh trích xuất thành công: {manifest['copied_count']}/{manifest['total_referenced']}")
    if manifest["missing_count"]:
        print(f"  - [CẢNH BÁO] Thiếu {manifest['missing_count']} ảnh (xem media_manifest.json)")
    print(f"  - Tệp dữ liệu JSON: {parsed_json_path}")
    print(f"  - Gói Prompt cho AI Agent: {prompt_pack}")
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    load_dotenv()
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    allow_ext = not args.no_external_notes
    id_source = args.deck or args.module
    deck_name = args.deck or f"UMP::{args.module.upper()}"

    doc = parse_notion_export(args.input_path, module_tag=args.module)
    try:
        manifest = export_media_bundle(doc, out_dir)
        gen = GeminiAnkiGenerator(model=args.model)

        print("[1/3] Đang phân rã Đơn vị Kiến thức Nguyên tử (AKU) từ chữ + ảnh...")
        aku_result = gen.decompose_akus(doc)
        aku_path = out_dir / f"akus_{args.module.lower()}.json"
        aku_path.write_text(aku_result.model_dump_json(indent=2), encoding="utf-8")
        print(f"  -> Đã trích xuất {len(aku_result.akus)} AKU ({aku_path})")

        generated_tsvs: list[Path] = []

        if args.type in ("mcq", "both"):
            print("[2/3] Đang sinh bộ thẻ MCQ - KIET (12 cột)...")
            mcq_batch = gen.generate_mcq_cards(
                doc, aku_result, allow_external_notes=allow_ext, deck_name=id_source
            )
            mcq_tsv = export_mcq_tsv(mcq_batch.cards, out_dir / f"{args.module.lower()}_mcq.tsv")
            generated_tsvs.append(mcq_tsv)
            cov = check_aku_coverage(aku_path, mcq_batch.covered_aku_ids)
            rep = validate_tsv_file(
                mcq_tsv,
                "mcq",
                media_dir=out_dir / "media",
                strict=True,
                allow_external_notes=allow_ext,
            )
            print(f"  -> Xuất: {mcq_tsv} ({rep.total_rows} thẻ | Phủ AKU: {cov['coverage_percent']}%)")
            if cov["missing_count"] > 0:
                print(
                    f"  -> [LỖI ZERO-OMISSION MCQ]: Còn thiếu {cov['missing_count']} AKU: {cov['missing_aku_ids']}"
                )
                return 1
            if not rep.is_valid:
                print("  -> [LỖI KIỂM ĐỊNH MCQ]:", rep.errors)
                return 1

        if args.type in ("cloze", "both"):
            print("[2/3] Đang sinh bộ thẻ Cloze card - KIET (10 cột)...")
            clz_batch = gen.generate_cloze_cards(
                doc, aku_result, allow_external_notes=allow_ext, deck_name=id_source
            )
            clz_tsv = export_cloze_tsv(clz_batch.cards, out_dir / f"{args.module.lower()}_cloze.tsv")
            generated_tsvs.append(clz_tsv)
            cov = check_aku_coverage(aku_path, clz_batch.covered_aku_ids)
            rep = validate_tsv_file(
                clz_tsv,
                "cloze",
                media_dir=out_dir / "media",
                strict=True,
                allow_external_notes=allow_ext,
            )
            print(f"  -> Xuất: {clz_tsv} ({rep.total_rows} thẻ | Phủ AKU: {cov['coverage_percent']}%)")
            if cov["missing_count"] > 0:
                print(
                    f"  -> [LỖI ZERO-OMISSION CLOZE]: Còn thiếu {cov['missing_count']} AKU: {cov['missing_aku_ids']}"
                )
                return 1
            if not rep.is_valid:
                print("  -> [LỖI KIỂM ĐỊNH CLOZE]:", rep.errors)
                return 1

        bundle_zip = export_anki_bundle_zip(
            generated_tsvs,
            out_dir / "media",
            out_dir / f"{args.module.lower()}_anki_bundle.zip",
        )
        apkg_file = export_apkg_from_tsv(
            generated_tsvs,
            out_dir / "media",
            out_dir / f"{args.module.lower()}_anki_deck.apkg",
            deck_name=deck_name,
        )
        print(
            f"[3/3] Hoàn tất! Đã đóng gói {manifest['copied_count']} ảnh:\n"
            f"  - Gói Anki 1 bước (.apkg): {apkg_file}\n"
            f"  - Gói ZIP (.tsv + media): {bundle_zip}"
        )
        return 0
    finally:
        if doc.temp_extract_dir:
            shutil.rmtree(doc.temp_extract_dir, ignore_errors=True)


def cmd_validate(args: argparse.Namespace) -> int:
    rep = validate_tsv_file(
        args.tsv_path,
        args.type,
        media_dir=args.media_dir,
        strict=args.strict,
        allow_external_notes=not args.no_external_notes,
    )
    print(f"Kiểm định: {rep.tsv_path} | Loại: {rep.card_type.upper()} | Số thẻ: {rep.total_rows}")
    if rep.answer_distribution:
        print(f"Phân bố đáp án MCQ: {rep.answer_distribution}")
    if rep.warnings:
        print(f"Cảnh báo ({len(rep.warnings)}):")
        for w in rep.warnings:
            print(f"  - [WARN] {w}")
    if rep.errors:
        print(f"Lỗi ({len(rep.errors)}):")
        for e in rep.errors:
            print(f"  - [ERR] {e}")
        return 1
    print("[PASS] Tệp TSV hợp lệ 100%, sẵn sàng nhập vào Anki.")
    return 0


def cmd_bundle(args: argparse.Namespace) -> int:
    zip_out = export_anki_bundle_zip(args.tsv_paths, args.media_dir, args.output)
    print(f"[OK] Đã đóng gói TSV + ảnh thành tệp ZIP: {zip_out}")
    return 0


def cmd_apkg(args: argparse.Namespace) -> int:
    apkg_out = export_apkg_from_tsv(
        args.tsv_paths,
        args.media_dir,
        args.output,
        deck_name=args.deck,
    )
    print(f"[OK] Đã xuất gói Anki hoàn chỉnh (.apkg): {apkg_out} (Deck: {args.deck})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ump-anki",
        description="Công cụ chuyển đổi bài soạn Notion (.md/.zip + ảnh hoặc ảnh rời) sang Anki TSV/ZIP/APKG chuẩn UMP.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser(
        "prepare",
        help="Chế độ Hybrid 1 (không dùng API): tiền xử lý Notion + gom ảnh + tạo gói Prompt cho AI Agent.",
    )
    p_prep.add_argument("input_path", help="Đường dẫn tệp .zip, thư mục, tệp .md hoặc tệp ảnh")
    p_prep.add_argument("--module", default="UMP", help="Mã học phần để đặt tên tệp đầu ra (VD: tuyengiap)")
    p_prep.add_argument("--deck", default=None, help="Tên deck Anki để sinh tiền tố ID (VD: 'Y3::Nội tiết::thuốc tuyến giáp')")
    p_prep.add_argument("--type", choices=["mcq", "cloze", "both"], default="both")
    p_prep.add_argument("--output", default="workspace/output", help="Thư mục đầu ra")
    p_prep.add_argument(
        "--no-external-notes",
        action="store_true",
        help="Đóng nguồn tuyệt đối: cấm thêm kiến thức ngoài bài soạn vào note/explanation.",
    )
    p_prep.set_defaults(func=cmd_prepare)

    p_gen = sub.add_parser(
        "generate",
        help="Chế độ Hybrid 2 (tự động qua Gemini API): phân rã AKU -> sinh thẻ -> kiểm định -> xuất cả .apkg và .zip.",
    )
    p_gen.add_argument("input_path", help="Đường dẫn tệp .zip, thư mục, tệp .md hoặc tệp ảnh")
    p_gen.add_argument("--module", default="UMP", help="Mã học phần để đặt tên tệp đầu ra (VD: tuyengiap)")
    p_gen.add_argument("--deck", default=None, help="Tên deck Anki để đặt tên deck .apkg và sinh ID thẻ (VD: 'Y3::Nội tiết::thuốc tuyến giáp')")
    p_gen.add_argument("--type", choices=["mcq", "cloze", "both"], required=True)
    p_gen.add_argument("--output", default="workspace/output", help="Thư mục đầu ra")
    p_gen.add_argument("--model", default=None, help="Tên model Gemini (mặc định đọc từ GEMINI_MODEL)")
    p_gen.add_argument(
        "--no-external-notes",
        action="store_true",
        help="Đóng nguồn tuyệt đối: cấm thêm kiến thức ngoài bài soạn vào note/explanation.",
    )
    p_gen.set_defaults(func=cmd_generate)

    p_val = sub.add_parser(
        "validate",
        help="Kiểm định tệp .tsv trước khi nhập vào Anki.",
    )
    p_val.add_argument("tsv_path", help="Đường dẫn tệp .tsv cần kiểm định")
    p_val.add_argument("--type", choices=["mcq", "cloze"], required=True)
    p_val.add_argument("--media-dir", default=None, help="Thư mục chứa ảnh để đối chiếu thẻ <img>")
    p_val.add_argument(
        "--strict",
        action="store_true",
        help="Bật kiểm định nghiêm ngặt: thiếu ảnh, nguồn ngoài whitelist, hoặc sai khoang cách ly sẽ bị [FAIL].",
    )
    p_val.add_argument(
        "--no-external-notes",
        action="store_true",
        help="Từ chối mọi thẻ có chứa nguồn ngoài hoặc khối bổ sung kiến thức ngoài bài.",
    )
    p_val.set_defaults(func=cmd_validate)

    p_bun = sub.add_parser(
        "bundle",
        help="Đóng gói tệp .tsv và thư mục ảnh media/ thành một tệp .zip duy nhất.",
    )
    p_bun.add_argument("tsv_paths", nargs="+", help="Một hoặc nhiều tệp .tsv cần đóng gói")
    p_bun.add_argument("--media-dir", default="workspace/output/media", help="Thư mục chứa ảnh media")
    p_bun.add_argument(
        "--output",
        default="workspace/output/anki_bundle.zip",
        help="Đường dẫn tệp .zip đầu ra",
    )
    p_bun.set_defaults(func=cmd_bundle)

    p_apkg = sub.add_parser(
        "apkg",
        help="Xuất trực tiếp tệp .tsv và thư mục ảnh media/ thành gói .apkg (nhập 1 bước vào Anki).",
    )
    p_apkg.add_argument("tsv_paths", nargs="+", help="Một hoặc nhiều tệp .tsv cần đóng gói")
    p_apkg.add_argument("--media-dir", default="workspace/output/media", help="Thư mục chứa ảnh media")
    p_apkg.add_argument("--deck", default="UMP Notion Deck", help="Tên bộ thẻ (Deck) trong Anki")
    p_apkg.add_argument(
        "--output",
        default="workspace/output/anki_deck.apkg",
        help="Đường dẫn tệp .apkg đầu ra",
    )
    p_apkg.set_defaults(func=cmd_apkg)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
