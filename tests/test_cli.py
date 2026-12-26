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


if __name__ == "__main__":
    unittest.main()
