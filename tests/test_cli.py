import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))
sys.path.insert(0, str(ROOT_DIR))

from ump_anki.cli import main


class TestCliWorkflow(unittest.TestCase):
    def test_cli_prepare_end_to_end(self):
        sample_dir = ROOT_DIR / "tests/fixtures/sample_export"
        with tempfile.TemporaryDirectory() as tmp:
            code = main(
                [
                    "prepare",
                    str(sample_dir),
                    "--module",
                    "TIMMACH",
                    "--type",
                    "both",
                    "--output",
                    tmp,
                ]
            )
            self.assertEqual(code, 0)
            out = Path(tmp)
            self.assertTrue((out / "parsed_timmach.json").exists())
            self.assertTrue((out / "media_manifest.json").exists())
            self.assertTrue((out / "agent_prompt_pack_timmach.md").exists())
            exported_imgs = list((out / "media").glob("ump_timmach_01_*.png"))
            self.assertEqual(len(exported_imgs), 1)

    def test_cli_prepare_standalone_image_no_external_notes(self):
        img_file = ROOT_DIR / "tests/fixtures/sample_export/Hình minh họa/Sơ đồ tiền tải.png"
        with tempfile.TemporaryDirectory() as tmp:
            code = main(
                [
                    "prepare",
                    str(img_file),
                    "--module",
                    "ANH",
                    "--type",
                    "mcq",
                    "--no-external-notes",
                    "--output",
                    tmp,
                ]
            )
            self.assertEqual(code, 0)
            out = Path(tmp)
            pack = (out / "agent_prompt_pack_anh.md").read_text(encoding="utf-8")
            self.assertIn("--no-external-notes", pack)
            exported_imgs = list((out / "media").glob("ump_anh_01_*.png"))
            self.assertEqual(len(exported_imgs), 1)

    def test_chunk_sections_splits_by_chars_and_images(self):
        from ump_anki.llm_client import _chunk_sections
        from ump_anki.notion_parser import ParsedSection

        secs = [
            ParsedSection(
                breadcrumb=f"Doc.md > Sec {i}",
                heading_level=1,
                heading_title=f"Sec {i}",
                content="A" * 500,
                images=[],
            )
            for i in range(5)
        ]
        chunks = _chunk_sections(secs, max_chars=1300, max_images=6)
        self.assertGreaterEqual(len(chunks), 2)
        self.assertEqual(sum(len(c) for c in chunks), 5)

    def test_cli_bundle_creates_zip_with_tsv_and_media(self):
        import zipfile

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tsv_file = tmp_path / "sample_mcq.tsv"
            tsv_file.write_text("#separator:tab\n", encoding="utf-8")
            media_dir = tmp_path / "media"
            media_dir.mkdir()
            (media_dir / "img_01.png").write_bytes(b"png-data")
            out_zip = tmp_path / "bundle.zip"

            code = main(
                [
                    "bundle",
                    str(tsv_file),
                    "--media-dir",
                    str(media_dir),
                    "--output",
                    str(out_zip),
                ]
            )
            self.assertEqual(code, 0)
            self.assertTrue(out_zip.exists())
            with zipfile.ZipFile(out_zip, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("sample_mcq.tsv", names)
                self.assertIn("media/img_01.png", names)

    def test_cli_apkg_creates_valid_anki_package(self):
        import json
        import sqlite3
        import zipfile
        from schemas.models import ClozeCardKiet, McqCardKiet
        from ump_anki.tsv_exporter import export_cloze_tsv, export_mcq_tsv

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mcq_tsv = export_mcq_tsv(
                [
                    McqCardKiet(
                        id="UMP_TEST_MCQ_001",
                        Question="Câu hỏi test?",
                        A="Đáp án A",
                        B="Đáp án B",
                        C="Đáp án C",
                        D="Đáp án D",
                        Correct_answer="A",
                        explanation="Giải thích.",
                        image='<img src="img_01.png">',
                        source="Test.md > Mục 1",
                    )
                ],
                tmp_path / "test_mcq.tsv",
            )
            clz_tsv = export_cloze_tsv(
                [
                    ClozeCardKiet(
                        id="UMP_TEST_CLZ_001",
                        **{
                            "Cau hoi": "Test {{c1::clz1}} và {{c2::clz2}}.",
                            "Dap an": "clz1, clz2",
                            "Source": "Test.md > Mục 2",
                        },
                    )
                ],
                tmp_path / "test_clz.tsv",
            )
            media_dir = tmp_path / "media"
            media_dir.mkdir()
            (media_dir / "img_01.png").write_bytes(b"png-data")
            out_apkg = tmp_path / "deck.apkg"

            code = main(
                [
                    "apkg",
                    str(mcq_tsv),
                    str(clz_tsv),
                    "--media-dir",
                    str(media_dir),
                    "--deck",
                    "UMP::Test",
                    "--output",
                    str(out_apkg),
                ]
            )
            self.assertEqual(code, 0)
            self.assertTrue(out_apkg.exists())
            with zipfile.ZipFile(out_apkg, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("collection.anki2", names)
                self.assertIn("media", names)
                self.assertIn("0", names)
                media_map = json.loads(zf.read("media").decode("utf-8"))
                self.assertEqual(media_map, {"0": "img_01.png"})
                db_bytes = zf.read("collection.anki2")

            db_file = tmp_path / "check.anki2"
            db_file.write_bytes(db_bytes)
            conn = sqlite3.connect(str(db_file))
            try:
                note_count = conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
                card_count = conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
                self.assertEqual(note_count, 2)
                self.assertEqual(card_count, 3)  # 1 MCQ + 2 Cloze cards (c1, c2)
            finally:
                conn.close()

    def test_cli_prepare_with_deck_uses_safe_filename(self):
        sample_dir = ROOT_DIR / "tests/fixtures/sample_export"
        with tempfile.TemporaryDirectory() as tmp:
            code = main(
                [
                    "prepare",
                    str(sample_dir),
                    "--module",
                    "NOITIET",
                    "--deck",
                    "Y3::Nội tiết::thuốc tuyến giáp",
                    "--type",
                    "mcq",
                    "--output",
                    tmp,
                ]
            )
            self.assertEqual(code, 0)
            out = Path(tmp)
            pack_path = out / "agent_prompt_pack_noitiet.md"
            self.assertTrue(pack_path.exists())
            pack_text = pack_path.read_text(encoding="utf-8")
            self.assertIn("noitiet_thuoctuyengiap_001", pack_text)

    def test_cli_prepare_slide_pdf_includes_slide_rules(self):
        import pymupdf

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            pdf_path = tmp_path / "slide.pdf"
            doc_pdf = pymupdf.open()
            p1 = doc_pdf.new_page()
            p1.insert_text((72, 72), "Hieu ung Wolff-Chaikoff")
            doc_pdf.save(str(pdf_path))
            doc_pdf.close()

            out_dir = tmp_path / "out"
            code = main(
                [
                    "prepare",
                    str(pdf_path),
                    "--module",
                    "GIAP",
                    "--type",
                    "mcq",
                    "--output",
                    str(out_dir),
                ]
            )
            self.assertEqual(code, 0)
            pack = (out_dir / "agent_prompt_pack_giap.md").read_text(encoding="utf-8")
            self.assertIn("Weighted Slide IR", pack)
            self.assertEqual(len(list((out_dir / "media").glob("ump_giap_s01_*.png"))), 1)

    def test_cli_review_akus_creates_checkpoint_md(self):
        import json

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            aku_file = tmp_path / "akus.json"
            aku_file.write_text(
                json.dumps(
                    {
                        "module_tag": "GIAP",
                        "total_akus": 1,
                        "akus": [
                            {
                                "aku_id": "AKU_001",
                                "section_breadcrumb": "Slide 17",
                                "category": "duoc_ly_pk_pd",
                                "fact_summary": "PTU cho 3 tháng đầu",
                                "salience_tier": "P0_special",
                                "origin": "handwritten",
                                "slide_number": 17,
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            cp_out = tmp_path / "cp.md"
            code = main(["review-akus", str(aku_file), "--output", str(cp_out)])
            self.assertEqual(code, 0)
            self.assertTrue(cp_out.exists())
            self.assertIn("PTU cho 3 tháng đầu", cp_out.read_text(encoding="utf-8"))

    def test_llm_client_chunked_signature_and_scoped_retry(self):
        import types as py_types
        from unittest.mock import patch
        from schemas.models import AkuDecompositionResult, AtomicKnowledgeUnit, McqBatchResult, McqCardKiet
        from ump_anki.llm_client import GeminiAnkiGenerator, _select_sections_for_akus
        from ump_anki.notion_parser import ParsedNotionDocument, ParsedSection

        secs = [
            ParsedSection(breadcrumb=f"Doc.md > Sec {i}", heading_level=1, heading_title=f"Sec {i}", content=f"Body {i}", slide_number=i)
            for i in range(1, 5)
        ]
        akus = [
            AtomicKnowledgeUnit(
                aku_id="AKU_001",
                section_breadcrumb="Doc.md > Sec 3",
                category="duoc_ly_pk_pd",
                fact_summary="Fact 3",
                suggested_ump_pattern="Mô hình 9",
                slide_number=3,
            )
        ]
        selected = _select_sections_for_akus(secs, akus)
        self.assertEqual([s.slide_number for s in selected], [3])

        # Kiểm tra generate_mcq_cards truyền deck_name không còn bị TypeError
        gen = object.__new__(GeminiAnkiGenerator)
        gen.model = "mock"
        gen.rules = {
            "ump_exam_logic": "logic",
            "closed_world_policy": "policy",
            "slide_notes_logic": "slide",
            "verified_sources": "whitelist",
            "generate_mcq": "mcq",
            "generate_cloze": "cloze",
        }
        gen.max_chars_per_chunk = 12000
        gen.max_images_per_chunk = 6

        class _FakeModels:
            def generate_content(self, **kwargs):
                batch = McqBatchResult(
                    cards=[
                        McqCardKiet(
                            id="tmp_001",
                            Question="Test?",
                            A="A",
                            B="B",
                            C="C",
                            D="D",
                            Correct_answer="A",
                            explanation="OK",
                            source="Doc.md > Sec 3",
                        )
                    ],
                    covered_aku_ids=["AKU_001"],
                )
                return type("Resp", (), {"text": batch.model_dump_json()})()

        gen.client = type("FakeClient", (), {"models": _FakeModels()})()
        doc = ParsedNotionDocument(source_file="Doc.md", module_tag="NOITIET", sections=secs[:3], all_images=[])

        fake_types = py_types.SimpleNamespace(GenerateContentConfig=lambda **kw: kw)
        fake_genai = py_types.SimpleNamespace(types=fake_types)
        fake_google = py_types.SimpleNamespace(genai=fake_genai)
        with patch.dict(sys.modules, {"google": fake_google, "google.genai": fake_genai, "google.genai.types": fake_types}):
            res = gen.generate_mcq_cards(
                doc,
                AkuDecompositionResult(module_tag="NOITIET", total_akus=1, akus=akus),
                deck_name="Y3::Nội tiết::thuốc tuyến giáp",
                difficulty="high_order",
            )
        self.assertEqual(res.cards[0].id, "noitiet_thuoctuyengiap_001")

    def test_slide_roles_global_lesson_map_and_cross_slide_injection(self):
        import types as py_types
        from unittest.mock import patch
        import pymupdf
        from schemas.models import AkuDecompositionResult, AtomicKnowledgeUnit, McqBatchResult, McqCardKiet
        from ump_anki.llm_client import GeminiAnkiGenerator, build_global_lesson_map
        from ump_anki.notion_parser import parse_notion_export

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            pdf_path = tmp_path / "ump_lecture.pdf"
            doc_pdf = pymupdf.open()
            p1 = doc_pdf.new_page()
            p1.insert_htmlbox((50, 50, 500, 300), "Mục tiêu học tập<br>1. Phân định các nhóm thuốc điều trị tuyến giáp")
            p2 = doc_pdf.new_page()
            p2.insert_htmlbox((50, 50, 500, 300), "Đặc điểm dược động học<br>Muối Iodide: thải qua thận, T 1/2 ?")
            p3 = doc_pdf.new_page()
            p3.insert_htmlbox((50, 50, 500, 300), "Clicker 1<br>BN nữ 45 tuổi được chẩn đoán suy giáp...")
            p4 = doc_pdf.new_page()
            p4.insert_htmlbox((50, 50, 500, 300), "Thông điệp quan trọng<br>An toàn phóng xạ là mối quan tâm lớn nhất")
            doc_pdf.save(str(pdf_path))
            doc_pdf.close()

            parsed = parse_notion_export(pdf_path, module_tag="GIAP")
            try:
                gmap = build_global_lesson_map(parsed)
                self.assertIn("[LEARNING_OBJECTIVES]", gmap)
                self.assertIn("[CLICKER_QUESTION]", gmap)
                self.assertIn("[TAKE_HOME_SUMMARY]", gmap)

                # Kiểm tra CLI prepare với --difficulty high_order
                out_dir = tmp_path / "prep_out"
                code = main(
                    [
                        "prepare",
                        str(pdf_path),
                        "--module",
                        "GIAP",
                        "--type",
                        "mcq",
                        "--difficulty",
                        "high_order",
                        "--output",
                        str(out_dir),
                    ]
                )
                self.assertEqual(code, 0)
                pack = (out_dir / "agent_prompt_pack_giap.md").read_text(encoding="utf-8")
                self.assertIn("--difficulty high_order", pack)
                self.assertIn("GLOBAL LESSON MAP", pack)

                # Kiểm tra _generate_cards_chunked tự động đính kèm nội dung của slide liên kết chéo (cross_slide_refs)
                captured_prompts: list[str] = []
                gen = object.__new__(GeminiAnkiGenerator)
                gen.model = "mock"
                gen.rules = {
                    "ump_exam_logic": "logic",
                    "closed_world_policy": "policy",
                    "slide_notes_logic": "slide",
                    "verified_sources": "whitelist",
                    "generate_mcq": "mcq",
                    "generate_cloze": "cloze",
                }
                gen.max_chars_per_chunk = 100
                gen.max_images_per_chunk = 1

                class _CaptureModels:
                    def generate_content(self, **kwargs):
                        captured_prompts.append(str(kwargs["contents"][0]))
                        batch = McqBatchResult(
                            cards=[
                                McqCardKiet(
                                    id="tmp_001",
                                    Question="Câu tổng hợp?",
                                    A="A",
                                    B="B",
                                    C="C",
                                    D="D",
                                    Correct_answer="A",
                                    explanation="<b>[Vận dụng cao]</b> <b>Đáp án đúng (A):</b> OK.",
                                    source="ump_lecture.pdf > Slide 02 & Slide 04",
                                )
                            ],
                            covered_aku_ids=["AKU_001"],
                        )
                        return type("Resp", (), {"text": batch.model_dump_json()})()

                gen.client = type("FakeClient", (), {"models": _CaptureModels()})()
                aku_cross = AtomicKnowledgeUnit(
                    aku_id="AKU_001",
                    section_breadcrumb=parsed.sections[1].breadcrumb,
                    category="duoc_ly_pk_pd",
                    fact_summary="Nối Slide 2 với Slide 4",
                    suggested_ump_pattern="Mô hình 7",
                    bloom_level="analyze",
                    target_bloom_levels=["remember", "analyze"],
                    slide_number=2,
                    cross_slide_refs=[4],
                )
                fake_types = py_types.SimpleNamespace(GenerateContentConfig=lambda **kw: kw)
                fake_genai = py_types.SimpleNamespace(types=fake_types)
                fake_google = py_types.SimpleNamespace(genai=fake_genai)
                with patch.dict(sys.modules, {"google": fake_google, "google.genai": fake_genai, "google.genai.types": fake_types}):
                    gen.generate_mcq_cards(
                        parsed,
                        AkuDecompositionResult(module_tag="GIAP", total_akus=1, akus=[aku_cross]),
                        difficulty="all",
                    )
                self.assertEqual(len(captured_prompts), 1)
                self.assertIn("An toàn phóng xạ là mối quan tâm lớn nhất", captured_prompts[0])
            finally:
                if parsed.temp_extract_dir:
                    import shutil

                    shutil.rmtree(parsed.temp_extract_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
