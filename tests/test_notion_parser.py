import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))
sys.path.insert(0, str(ROOT_DIR))

from ump_anki.notion_parser import (
    clean_notion_filename,
    convert_notion_latex_to_anki_mathjax,
    parse_notion_export,
)


class TestNotionParser(unittest.TestCase):
    def test_clean_notion_uuid_filename(self):
        cleaned = clean_notion_filename(
            "Sinh lý Tim mạch a1b2c3d4e5f60718293a4b5c6d7e8f90.md"
        )
        self.assertEqual(cleaned, "Sinh lý Tim mạch.md")

    def test_latex_to_anki_mathjax_preserves_currency(self):
        sample = r"Công thức $$EF = \frac{SV}{EDV}$$ với $EF \ge 55\%$ và giá $50 đến $100."
        converted = convert_notion_latex_to_anki_mathjax(sample)
        self.assertIn(r"\[EF = \frac{SV}{EDV}\]", converted)
        self.assertIn(r"\(EF \ge 55\%\)", converted)
        self.assertIn("$50 đến $100", converted)

    def test_parse_directory_with_vietnamese_encoded_image(self):
        sample_dir = ROOT_DIR / "tests/fixtures/sample_export"
        doc = parse_notion_export(sample_dir, module_tag="TIMMACH")
        self.assertEqual(len(doc.sections), 2)
        self.assertEqual(
            doc.sections[0].breadcrumb,
            "Sinh lý Tim mạch.md > Sinh lý Tim mạch > 1. Định luật Frank-Starling",
        )
        self.assertEqual(len(doc.all_images), 1)
        img = doc.all_images[0]
        self.assertIsNotNone(img.source_path)
        self.assertTrue(Path(img.source_path).exists())
        self.assertTrue(img.normalized_name.startswith("ump_timmach_01_"))
        self.assertIn(r"\(EF \ge 55\%\)", doc.sections[0].content)

    def test_parse_zip_export(self):
        sample_dir = ROOT_DIR / "tests/fixtures/sample_export"
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "notion_export.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                for p in sample_dir.rglob("*"):
                    if p.is_file():
                        zf.write(p, arcname=p.relative_to(sample_dir))
            doc = parse_notion_export(zip_path, module_tag="TIM")
            self.assertEqual(len(doc.sections), 2)
            self.assertEqual(len(doc.all_images), 1)
            self.assertIsNotNone(doc.all_images[0].source_path)

    def test_parse_standalone_image_file(self):
        img_file = ROOT_DIR / "tests/fixtures/sample_export/Hình minh họa/Sơ đồ tiền tải.png"
        doc = parse_notion_export(img_file, module_tag="TIM")
        self.assertEqual(len(doc.sections), 1)
        self.assertEqual(len(doc.all_images), 1)
        self.assertTrue(doc.all_images[0].normalized_name.startswith("ump_tim_01_"))
        self.assertIsNotNone(doc.all_images[0].source_path)

    def test_parse_image_only_directory(self):
        img_dir = ROOT_DIR / "tests/fixtures/sample_export/Hình minh họa"
        doc = parse_notion_export(img_dir, module_tag="TIM")
        self.assertEqual(len(doc.sections), 1)
        self.assertEqual(len(doc.all_images), 1)

    def test_md_image_with_parentheses_and_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            img_path = tmp_path / "hinh_(1).png"
            img_path.write_bytes(b"fake-png-bytes")
            md_path = tmp_path / "BaiHoc.md"
            md_path.write_text(
                '# Tiêu đề\n\n![Sơ đồ](hinh_(1).png "Chú thích ảnh")\n',
                encoding="utf-8",
            )
            doc = parse_notion_export(md_path, module_tag="TEST")
            self.assertEqual(len(doc.all_images), 1)
            self.assertEqual(doc.all_images[0].decoded_ref, "hinh_(1).png")
            self.assertIsNotNone(doc.all_images[0].source_path)


if __name__ == "__main__":
    unittest.main()
