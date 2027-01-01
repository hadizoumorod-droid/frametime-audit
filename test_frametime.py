import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from frametime import analyze, chart, main, read_frames, summary


class FrameTests(unittest.TestCase):
    def test_average_uses_elapsed_time(self):
        self.assertEqual(analyze([5, 15])["average_fps"], 100)

    def test_percentiles_and_slowest_percent(self):
        report = analyze(list(range(200, 0, -1)))
        self.assertEqual([report[k] for k in ("p50_ms", "p95_ms", "p99_ms")], [100, 190, 198])
        self.assertAlmostEqual(report["one_percent_low_fps"], 1000 / 199.5)

    def test_small_capture_and_equal_to_budget(self):
        r = analyze([20], 50)
        self.assertEqual(r["one_percent_low_fps"], 50)
        self.assertEqual(r["over_budget_frames"], 0)
        self.assertIsNone(r["streak_start"])
        self.assertIn("Longest over-budget streak 0", summary(r))

    def test_streak_ends_on_last_frame(self):
        r = analyze([30, 5, 35, 40, 32])
        self.assertEqual((r["peak_frame"], r["streak_start"], r["longest_streak"]), (4, 3, 3))
        self.assertEqual(r["over_budget_pct"], 80)

    def test_ties_use_first_streak_and_peak(self):
        r = analyze([30, 40, 1, 40, 30])
        self.assertEqual((r["streak_start"], r["peak_frame"]), (1, 2))

    def test_invalid_targets_and_samples(self):
        for bad in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                analyze([1], bad)
            with self.assertRaises(ValueError):
                analyze([bad])

    def test_csv_quoting_bom_and_empty_lines(self):
        data = '\ufeffname, ms \r\n"walk, run",16.2\r\n\r\njump,18\r\n'
        self.assertEqual(read_frames(io.StringIO(data), "ms"), [16.2, 18])

    def test_missing_empty_ambiguous_or_short_csv(self):
        for data in ("", "ms\n", "time\n3", "ms,ms\n2,3", "id,ms\n1"):
            with self.assertRaises(ValueError):
                read_frames(io.StringIO(data), "ms")

    def test_bad_sample_names_line(self):
        for bad in ("0", "-5", "oops", "nan", "inf"):
            with self.assertRaisesRegex(ValueError, "line 3"):
                read_frames(io.StringIO("ms\n4\n" + bad), "ms")

    def test_chart_preserves_a_single_spike_in_a_long_run(self):
        frames = [10] * 10000 + [35] + [10] * 5000
        svg = chart(frames, analyze(frames))
        root = ElementTree.fromstring(svg)
        spikes = [p for p in root.iter() if p.get("stroke") == "#ff9869"]
        self.assertEqual(len(spikes), 1)
        self.assertIn("V164.00", spikes[0].get("d"))

    def test_json_and_limit(self):
        for threshold, code in [(50, 0), (49.99, 1)]:
            with patch("sys.stdin", io.StringIO("ms\n10\n25")), contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["-", "--column", "ms", "--json", "--max-over-pct", str(threshold)]), code)
                self.assertEqual(json.loads(output.getvalue())["over_budget_pct"], 50)

    def test_refuses_to_overwrite_an_existing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.csv"
            path.write_text("frame_ms\n12")
            with self.assertRaises(SystemExit) as exit_info, contextlib.redirect_stderr(io.StringIO()):
                main([str(path), "--svg", str(path)])
            self.assertEqual(exit_info.exception.code, 2)
            self.assertEqual(path.read_text(), "frame_ms\n12")

    def test_documented_example(self):
        with Path(__file__).with_name("sample.csv").open() as file:
            frames = read_frames(file, "frame_ms")
        r = analyze(frames)
        self.assertEqual((r["frames"], r["over_budget_frames"], r["peak_frame"]), (180, 11, 93))
        self.assertEqual(chart(frames, r), Path(__file__).with_name("report.svg").read_text())


if __name__ == "__main__":
    unittest.main()
