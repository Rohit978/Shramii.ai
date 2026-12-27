"""Run without a model, package downloads or database servers."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fetch_model
from app.rules import calling, decide, parse_fields, preferred_slot


class PolicyTests(unittest.TestCase):
    def test_samples(self):
        path = Path(__file__).resolve().parents[1] / "data/samples.jsonl"
        for line in path.read_text(encoding="utf8").splitlines():
            sample = json.loads(line)
            with self.subTest(reply=sample["input"]):
                self.assertEqual(parse_fields(sample["input"]), sample["output"])

    def test_out_of_hours_and_ambiguity(self):
        for text in (
            "शाम 9 बजे", "शाम 09:00", "शाम २ बजे", "शाम नौ बजे", "सुबह 2 बजे",
            "सुबह 4 बजे", "सुबह चार बजे", "रात ११ बजे", "सुबह ०४ बजे",
            "9 am or 4 pm", "9 pm", "09:00 pm", "19:00", "14:00:30", "around 11 am",
        ):
            with self.subTest(text=text):
                self.assertIsNone(preferred_slot(text))

    def test_valid_hindi_times(self):
        for text, slot in [
            ("सुबह ९ बजे", "09:00"), ("ग्यारह बजे", "11:00"),
            ("दोपहर २ बजे", "14:00"), ("शाम चार बजे", "16:00"),
        ]:
            self.assertEqual(preferred_slot(text), slot)

    def test_full_slot_excludes_original(self):
        for available, expected in [
            (["16:00"], "none left tomorrow"), (["11:00", "16:00"], "11:00")
        ]:
            state = dict(
                original="16:00", available=available, choice="3", route=["calling", "detail"],
                details=parse_fields("AC leaks, near City Mall, 9 am"),
            )
            result = decide(state)
            self.assertEqual(result["status"], "full")
            self.assertIn(expected, result["message"])
            self.assertNotIn("16:00", result["message"])

    def test_priority_over_cancellation(self):
        for reply, expected in [
            ("Do not cancel", "review"), ("Burning smell", "urgent"),
            ("Do not call me again. Burning smell", "opt_out"),
        ]:
            result = calling({"choice": "2", "reply": reply})
            self.assertEqual(result["status"], expected)
            if expected == "opt_out":
                self.assertIn("Urgent", result["reason"])


class DownloadTests(unittest.TestCase):
    def test_bad_download_removes_partial_and_preserves_existing_file(self):
        with tempfile.NamedTemporaryFile(suffix=".gguf", delete=False) as f:
            f.write(b"old")
        target = Path(f.name)
        self.addCleanup(target.unlink, missing_ok=True)
        self.addCleanup(target.with_suffix(".part").unlink, missing_ok=True)
        with patch("fetch_model.urlopen", return_value=io.BytesIO(b"wrong")):
            with self.assertRaisesRegex(SystemExit, "checksum"):
                fetch_model.download(target)
        self.assertFalse(target.with_suffix(".part").exists())
        self.assertEqual(target.read_bytes(), b"old")
