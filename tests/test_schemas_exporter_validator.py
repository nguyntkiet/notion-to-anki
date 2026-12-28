import sys
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))
sys.path.insert(0, str(ROOT_DIR))

from schemas.models import CLOZE_COLUMNS, MCQ_COLUMNS, ClozeCardKiet, McqCardKiet
from ump_anki.qa_validator import validate_tsv_file
from ump_anki.tsv_exporter import export_cloze_tsv, export_mcq_tsv


class TestSchemasExporterValidator(unittest.TestCase):
    def test_mcq_rejects_option_prefix(self):
        with self.assertRaises(ValidationError):
            McqCardKiet(
                id="UMP_TIM_MCQ_001",
                Question="Tiếng T1 sinh ra chủ yếu do đóng van nào?",
                A="A. Van nhĩ thất",
                B="Van bán nguyệt",
                C="Van tĩnh mạch chủ",
                D="Van xoang vành",
                Correct_answer="A",
                explanation="Đóng van 2 lá và 3 lá đầu tâm thu.",
                source="Sinh lý Tim mạch.md > 2. Tiếng tim sinh lý",
            )

    def test_mcq_rejects_non_empty_my_note(self):
        with self.assertRaises(ValidationError):
            McqCardKiet(
                id="UMP_TIM_MCQ_002",
                Question="Tiếng T2 sinh ra do đóng van nào?",
                A="Van nhĩ thất",
                B="Van bán nguyệt",
                C="Van 2 lá",
                D="Van 3 lá",
                Correct_answer="B",
                explanation="Đóng van ĐMC và ĐMP đầu tâm trương.",
                source="Sinh lý Tim mạch.md > 2. Tiếng tim sinh lý",
                **{"my note": "Không được điền vào đây"},
            )

    def test_cloze_requires_valid_cloze_syntax(self):
        with self.assertRaises(ValidationError):
            ClozeCardKiet(
                id="UMP_TIM_CLZ_001",
                **{
                    "Cau hoi": "Câu này không có dấu ngoặc cloze",
                    "Dap an": "Tiền tải",
                    "Source": "Sinh lý Tim mạch.md > 1. Định luật Frank-Starling",
                },
            )

    def test_export_and_validate_mcq_tsv(self):
        cards = [
            McqCardKiet(
                id="UMP_TIM_MCQ_001",
                Question="Trong giới hạn sinh lý, sức co bóp cơ tim tăng khi tăng yếu tố nào?",
                A="Chiều dài sợi cơ tim cuối tâm trương",
                B="Kháng lực mạch ngoại biên đơn thuần",
                C="Thể tích cuối tâm thu giảm độc lập",
                D="Nhịp tim giảm sâu kéo dài",
                E="",
                Correct_answer="A",
                explanation=(
                    "<b>Đáp án đúng (A):</b> Theo định luật Frank-Starling, sức co bóp tỷ lệ thuận với tiền tải.\n"
                    "<b>Loại trừ:</b> Các phương án còn lại không phản ánh bản chất Frank-Starling."
                    "<hr><b>[Bổ sung chính thống – Nguồn: Guyton and Hall, 14th ed., Ch. 9]:</b> "
                    "Tăng giãn sợi cơ tim tối ưu hóa mức độ gối lên nhau giữa sợi actin và myosin."
                ),
                image="",
                source="Sinh lý Tim mạch.md > 1. Định luật Frank-Starling | Guyton and Hall (14th ed., Ch. 9)",
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tsv_path = export_mcq_tsv(cards, Path(tmp) / "tim_mcq.tsv")
            content = tsv_path.read_text(encoding="utf-8")
            # Không còn ký tự xuống dòng thô trong dòng dữ liệu
            data_lines = [ln for ln in content.splitlines() if not ln.startswith("#")]
            self.assertEqual(len(data_lines), 1)
            self.assertEqual(len(data_lines[0].split("\t")), len(MCQ_COLUMNS))
            self.assertIn("<br>", data_lines[0])

            report = validate_tsv_file(tsv_path, "mcq")
            self.assertTrue(report.is_valid, msg=str(report.errors))
            self.assertEqual(report.total_rows, 1)

    def test_export_and_validate_cloze_tsv(self):
        cards = [
            ClozeCardKiet(
                id="UMP_TIM_CLZ_001",
                **{
                    "Cau hoi": "Tiếng T1 sinh ra chủ yếu do đóng {{c1::các van nhĩ thất::nhóm van}} vào đầu thì {{c2::tâm thu}}.",
                    "Dap an": "Các van nhĩ thất (2 lá, 3 lá) – đầu thì tâm thu",
                    "Clinical_Note": "Nghe rõ nhất ở vùng mỏm tim.",
                    "Image": "",
                    "Source": "Sinh lý Tim mạch.md > 2. Tiếng tim sinh lý | Guyton and Hall (14th ed., Ch. 23)",
                    "Giai thich": "Đóng van 2 lá và 3 lá tạo rung động thành tim và cột máu.",
                    "Co che": "Áp suất tâm thất vượt áp suất tâm nhĩ → đóng đột ngột van nhĩ thất → tạo tiếng T1.",
                    "note": "[Nguồn: Guyton and Hall, 14th ed., Ch. 23] T1 có tần số thấp hơn và kéo dài hơn T2.",
                    "my note": "",
                },
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tsv_path = export_cloze_tsv(cards, Path(tmp) / "tim_cloze.tsv")
            content = tsv_path.read_text(encoding="utf-8")
            data_lines = [ln for ln in content.splitlines() if not ln.startswith("#")]
            self.assertEqual(len(data_lines), 1)
            self.assertEqual(len(data_lines[0].split("\t")), len(CLOZE_COLUMNS))

            report = validate_tsv_file(tsv_path, "cloze", strict=True)
            self.assertTrue(report.is_valid, msg=str(report.errors))
            self.assertEqual(report.total_rows, 1)

    def test_strict_validator_rejects_unwhitelisted_source(self):
        cards = [
            McqCardKiet(
                id="UMP_TIM_MCQ_003",
                Question="Tiền tải tăng khi nào?",
                A="Tăng thể tích cuối tâm trương",
                B="Giảm hồi lưu tĩnh mạch",
                C="Giảm thể tích nhát bóp",
                D="Co thắt tiểu động mạch",
                Correct_answer="A",
                explanation=(
                    "<b>Đáp án đúng (A):</b> Theo bài soạn.<hr>"
                    "<b>[Bổ sung chính thống – Nguồn: Blog Y Khoa Troi Noi]:</b> Ghi chú ngoài."
                ),
                source="Sinh lý Tim mạch.md > 1. Tiền tải | Blog Y Khoa Troi Noi",
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tsv_path = export_mcq_tsv(cards, Path(tmp) / "bad_src.tsv")
            report = validate_tsv_file(tsv_path, "mcq", strict=True)
            self.assertFalse(report.is_valid)
            self.assertTrue(any("whitelist" in e for e in report.errors))

    def test_strict_validator_rejects_missing_image_in_media_dir(self):
        cards = [
            ClozeCardKiet(
                id="UMP_TIM_CLZ_002",
                **{
                    "Cau hoi": "Xem hình {{c1::tiền tải}}.",
                    "Dap an": "tiền tải",
                    "Image": '<img src="khong_ton_tai.png">',
                    "Source": "Sinh lý Tim mạch.md > 1. Tiền tải",
                },
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            media_dir = Path(tmp) / "media"
            media_dir.mkdir()
            tsv_path = export_cloze_tsv(cards, Path(tmp) / "missing_img.tsv")
            report = validate_tsv_file(tsv_path, "cloze", media_dir=media_dir, strict=True)
            self.assertFalse(report.is_valid)
            self.assertTrue(any("khong_ton_tai.png" in e for e in report.errors))

    def test_no_external_notes_rejects_external_blocks(self):
        cards = [
            McqCardKiet(
                id="UMP_TIM_MCQ_004",
                Question="Tiền tải là gì?",
                A="Áp lực/thể tích cuối tâm trương",
                B="Sức cản ngoại biên",
                C="Tần số tim",
                D="Áp suất động mạch chủ",
                Correct_answer="A",
                explanation="<b>Đáp án đúng (A):</b> Theo bài.<hr><b>[Bổ sung chính thống – Nguồn: Guyton and Hall]:</b> Thêm.",
                source="Sinh lý Tim mạch.md > 1. Tiền tải | Guyton and Hall",
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tsv_path = export_mcq_tsv(cards, Path(tmp) / "ext.tsv")
            report = validate_tsv_file(tsv_path, "mcq", allow_external_notes=False)
            self.assertFalse(report.is_valid)
            self.assertTrue(any("--no-external-notes" in e for e in report.errors))

    def test_format_card_id_strips_academic_year(self):
        from schemas.models import format_card_id

        self.assertEqual(
            format_card_id("Y3::Nội tiết::thuốc tuyến giáp", 1),
            "noitiet_thuoctuyengiap_001",
        )
        self.assertEqual(
            format_card_id("y1::Giải phẫu::Chi trên", 12),
            "giaiphau_chitren_012",
        )
        self.assertEqual(format_card_id("TIMMACH", 5), "timmach_005")

    def test_whitelist_handles_edition_and_year(self):
        from ump_anki.qa_validator import is_whitelisted_source

        self.assertTrue(is_whitelisted_source("Katzung 15th ed."))
        self.assertTrue(is_whitelisted_source("Bộ Y tế 2020"))
        self.assertTrue(is_whitelisted_source("Guyton and Hall (14th ed., Ch. 9)"))
        self.assertFalse(is_whitelisted_source("Blog Y Khoa Troi Noi"))

    def test_heading_with_pipe_does_not_false_positive(self):
        cards = [
            McqCardKiet(
                id="UMP_TIM_MCQ_010",
                Question="Tiền tải là gì?",
                A="Thể tích cuối tâm trương",
                B="Sức cản ngoại biên",
                C="Tần số tim",
                D="Cung lượng tim",
                Correct_answer="A",
                explanation="<b>Đáp án đúng (A):</b> Theo bài soạn.",
                source="Bai1.md > Chương 1 | Đại cương > Mục A",
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tsv_path = export_mcq_tsv(cards, Path(tmp) / "pipe_heading.tsv")
            report = validate_tsv_file(tsv_path, "mcq", strict=True)
            self.assertTrue(report.is_valid, msg=str(report.errors))

    def test_strict_validator_rejects_lazy_option_and_unformatted_negation(self):
        cards = [
            McqCardKiet(
                id="UMP_TIM_MCQ_011",
                Question="Phát biểu nào sau đây không đúng về thuốc kháng giáp?",
                A="PTU ức chế TPO",
                B="Methimazole mạnh hơn PTU",
                C="Tất cả đều đúng",
                D="PTU ức chế chuyển T4 thành T3",
                Correct_answer="C",
                explanation="<b>Đáp án đúng (C):</b> Kiểm thử.",
                source="Giap.md > Mục 1",
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tsv_path = export_mcq_tsv(cards, Path(tmp) / "bad_ump.tsv")
            report = validate_tsv_file(tsv_path, "mcq", strict=True)
            self.assertFalse(report.is_valid)
            self.assertTrue(any("lười biếng" in e for e in report.errors))
            self.assertTrue(any("<b>KHÔNG</b>" in e for e in report.errors))

    def test_validator_warns_on_skew_length_duplicate_and_cloze_gap(self):
        mcq_cards = [
            McqCardKiet(
                id=f"UMP_SKEW_{i:03d}",
                Question=f"Câu hỏi số {i if i != 2 else 1} về tuyến giáp?",
                A=(
                    "Đáp án A rất dài để giải thích toàn bộ cơ chế bệnh sinh và chi tiết lâm sàng vượt trội hoàn toàn so với các phương án còn lại"
                    if i == 1
                    else f"Phương án A-{i}"
                ),
                B="Nhiễu B",
                C="Nhiễu C",
                D="Nhiễu D",
                Correct_answer="A",
                explanation="<b>Đáp án đúng (A):</b> Theo bài.",
                source="Giap.md > Mục 1",
            )
            for i in range(1, 9)
        ]
        clz_cards = [
            ClozeCardKiet(
                id="UMP_CLZ_GAP_001",
                **{
                    "Cau hoi": "T4 có T1/2 {{c1::6-7 ngày}} và T3 có T1/2 {{c3::1-2 ngày}}.",
                    "Dap an": "6-7 ngày; 1-2 ngày",
                    "Source": "Giap.md > Mục 1",
                },
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            mcq_tsv = export_mcq_tsv(mcq_cards, Path(tmp) / "skew.tsv")
            rep_mcq = validate_tsv_file(mcq_tsv, "mcq")
            self.assertTrue(any("mất cân bằng" in w or "lệch" in w for w in rep_mcq.warnings))
            self.assertTrue(any("dài bất thường" in w for w in rep_mcq.warnings))
            self.assertTrue(any("trùng nội dung" in w for w in rep_mcq.warnings))

            clz_tsv = export_cloze_tsv(clz_cards, Path(tmp) / "gap.tsv")
            rep_clz = validate_tsv_file(clz_tsv, "cloze")
            self.assertTrue(any("nhảy cóc" in w for w in rep_clz.warnings))

    def test_check_aku_coverage_and_checkpoint_report(self):
        import json
        from ump_anki.qa_validator import build_aku_checkpoint_report, check_aku_coverage

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            aku_json = tmp_path / "akus.json"
            aku_json.write_text(
                json.dumps(
                    {
                        "module_tag": "NOITIET",
                        "total_akus": 2,
                        "akus": [
                            {
                                "aku_id": "AKU_001",
                                "section_breadcrumb": "Giap.pdf > Slide 17",
                                "category": "duoc_ly_pk_pd",
                                "fact_summary": "Tam cá nguyệt đầu chuyển sang PTU",
                                "origin": "handwritten",
                                "salience_tier": "P0_special",
                                "detail_tags": ["ngoai_le", "bay_thi"],
                                "slide_number": 17,
                                "uncertainty_note": "",
                            },
                            {
                                "aku_id": "AKU_002",
                                "section_breadcrumb": "Giap.pdf > Slide 18",
                                "category": "duoc_ly_pk_pd",
                                "fact_summary": "Levothyroxine T1/2 = 6-7 ngày",
                                "origin": "slide_text",
                                "salience_tier": "P1_core",
                                "slide_number": 18,
                                "uncertainty_note": "Kiểm tra lại chữ mờ [?]",
                            },
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            cov = check_aku_coverage(aku_json, ["AKU_001"])
            self.assertEqual(cov["p0_total"], 1)
            self.assertEqual(cov["p0_covered"], 1)
            self.assertEqual(cov["handwritten_total"], 1)
            self.assertEqual(cov["uncertainty_count"], 1)

            cp_md = build_aku_checkpoint_report(aku_json, tmp_path / "checkpoint.md")
            txt = cp_md.read_text(encoding="utf-8")
            self.assertIn("AKU_001", txt)
            self.assertIn("Kiểm tra lại chữ mờ", txt)

    def test_apkg_deterministic_guid_and_filters_unused_media(self):
        import json
        import sqlite3
        import zipfile
        from ump_anki.apkg_exporter import export_apkg_from_tsv

        cards = [
            McqCardKiet(
                id="noitiet_001",
                Question="Câu test?",
                A="A1",
                B="B1",
                C="C1",
                D="D1",
                Correct_answer="A",
                explanation="Giải thích.",
                image='<img src="used.png">',
                source="Giap.md > Mục 1",
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tsv = export_mcq_tsv(cards, tmp_path / "test.tsv")
            media_dir = tmp_path / "media"
            media_dir.mkdir()
            (media_dir / "used.png").write_bytes(b"used")
            (media_dir / "unused_junk.png").write_bytes(b"unused")

            apkg1 = export_apkg_from_tsv([tsv], media_dir, tmp_path / "a1.apkg", deck_name="Y3::NoiTiet")
            apkg2 = export_apkg_from_tsv([tsv], media_dir, tmp_path / "a2.apkg", deck_name="Y3::NoiTiet")

            def _read_guids_and_media(apkg_file: Path):
                with zipfile.ZipFile(apkg_file, "r") as zf:
                    media_map = json.loads(zf.read("media").decode("utf-8"))
                    db_tmp = tmp_path / f"db_{apkg_file.stem}.anki2"
                    db_tmp.write_bytes(zf.read("collection.anki2"))
                conn = sqlite3.connect(str(db_tmp))
                try:
                    guids = [r[0] for r in conn.execute("SELECT guid FROM notes").fetchall()]
                finally:
                    conn.close()
                return guids, media_map

            g1, m1 = _read_guids_and_media(apkg1)
            g2, m2 = _read_guids_and_media(apkg2)
            self.assertEqual(g1, g2)
            self.assertEqual(m1, {"0": "used.png"})
            self.assertEqual(m1, m2)

    def test_bloom_distribution_and_apkg_tags(self):
        import sqlite3
        import zipfile
        from ump_anki.apkg_exporter import export_apkg_from_tsv

        mcq_cards = [
            McqCardKiet(
                id="giap_001",
                Question="T1/2 của Levothyroxine là bao nhiêu?",
                A="6–7 ngày",
                B="1–2 ngày",
                C="3,4–6 giờ",
                D="2 tháng",
                Correct_answer="A",
                explanation="<b>[Ghi nhớ]</b> <b>Đáp án đúng (A):</b> Theo bảng dược động học Slide 17.",
                source="Giap.pdf > Slide 17",
            ),
            McqCardKiet(
                id="giap_002",
                Question="Thai phụ 8 tuần bị cường giáp kèm tăng men gan cần lưu ý gì khi đổi từ Methimazole sang PTU?",
                A="Theo dõi sát chức năng gan vì PTU có nguy cơ gây viêm gan nặng",
                B="Không cần theo dõi vì PTU không chuyển hóa qua gan",
                C="Phối hợp thêm I-131 liều thấp để giảm liều PTU",
                D="Dùng lại Methimazole vì hiệu lực mạnh gấp 10 lần và an toàn cho thai",
                Correct_answer="A",
                explanation="<b>[Vận dụng cao]</b> <b>Đáp án đúng (A):</b> Tổng hợp Slide 17 và Slide 36.",
                source="Giap.pdf > Slide 17 & Slide 36",
            ),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tsv_path = export_mcq_tsv(mcq_cards, tmp_path / "bloom_mcq.tsv")
            rep = validate_tsv_file(tsv_path, "mcq", strict=True)
            self.assertTrue(rep.is_valid, msg=str(rep.errors))
            self.assertEqual(rep.bloom_distribution, {"remember": 1, "analyze": 1})

            apkg_path = export_apkg_from_tsv([tsv_path], None, tmp_path / "bloom.apkg", deck_name="Y3::NoiTiet")
            with zipfile.ZipFile(apkg_path, "r") as zf:
                db_tmp = tmp_path / "bloom.anki2"
                db_tmp.write_bytes(zf.read("collection.anki2"))
            conn = sqlite3.connect(str(db_tmp))
            try:
                tags = [r[0] for r in conn.execute("SELECT tags FROM notes ORDER BY id").fetchall()]
            finally:
                conn.close()
            self.assertEqual(tags, [" bloom::1_ghi_nho ", " bloom::4_van_dung_cao "])


if __name__ == "__main__":
    unittest.main()
