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


if __name__ == "__main__":
    unittest.main()
