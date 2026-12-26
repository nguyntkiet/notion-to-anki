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


if __name__ == "__main__":
    unittest.main()
