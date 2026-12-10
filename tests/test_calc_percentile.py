import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


TEMPLATE = (
    Path(__file__).resolve().parents[1]
    / "Working_Files" / "scripts" / "python" / "calc_percentile.py.template"
)


class PercentileReportUnitsTests(unittest.TestCase):
    def run_report(self, reports):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "input"
            parameter = source / "VOC"
            parameter.mkdir(parents=True)
            for name, header, value in reports:
                (parameter / name).write_text(
                    f"{header}\n\nVOC 1\n(24 hours/day processed)\n"
                    f"RECEPTOR\nx_km,y_km,VALUE\n647.741,5004.464,{value}\n",
                    encoding="utf-8",
                )
            destination = root / "output"
            script = TEMPLATE.read_text(encoding="utf-8")
            for key, value in {
                "TPL_SOURCE_ROOT_LITERAL": repr(str(source)),
                "TPL_DESTINATION_ROOT_LITERAL": repr(str(destination)),
                "TPL_GRANULARITIES_LITERAL": repr(["all"]),
                "TPL_PERCENTILES_LITERAL": repr([50]),
            }.items():
                script = script.replace("${" + key + "}", value)
            completed = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True, text=True, check=True,
            )
            output = (
                destination / "VOC" / "ALL" / "percentile_p50_all_all_data.csv"
            ).read_text(encoding="utf-8")
            return output, json.loads(completed.stdout)

    def test_reads_units_from_report_headers(self):
        for unit in ("Odour Units", "g/m**3", "ug/m**3"):
            with self.subTest(unit=unit):
                header = f"1 HOUR AVERAGE CONCENTRATION VALUES AT EACH RECEPTOR  ({unit})"
                output, _ = self.run_report([("input.csv", header, "2")])
                self.assertIn(f"CONCENTRATION VALUES AT EACH RECEPTOR  ({unit})", output.splitlines()[0])

    def test_conflicting_units_are_not_combined(self):
        title = "1 HOUR AVERAGE CONCENTRATION VALUES AT EACH RECEPTOR"
        output, summary = self.run_report([
            ("a.csv", f"{title} (Odour Units)", "2"),
            ("b.csv", f"{title} (g/m**3)", "8"),
        ])
        self.assertIn("(Odour Units)", output.splitlines()[0])
        self.assertIn("2.000000", output)
        self.assertIn("b.csv", summary["skipped_files"])
        self.assertTrue(any("b.csv" in warning for warning in summary["warnings"]))

    def test_missing_unit_is_not_invented_and_is_reported(self):
        output, summary = self.run_report([
            ("input.csv", "1 HOUR AVERAGE CONCENTRATION VALUES AT EACH RECEPTOR", "2"),
        ])
        self.assertNotIn("(g/m**3)", output.splitlines()[0])
        self.assertTrue(any("input.csv" in warning for warning in summary["warnings"]))

    def test_unit_can_come_from_a_later_report(self):
        title = "1 HOUR AVERAGE CONCENTRATION VALUES AT EACH RECEPTOR"
        output, summary = self.run_report([
            ("a.csv", title, "2"),
            ("b.csv", f"{title} (Odour Units)", "8"),
        ])
        self.assertIn("(Odour Units)", output.splitlines()[0])
        self.assertIn("5.000000", output)
        self.assertTrue(any("a.csv" in warning for warning in summary["warnings"]))


if __name__ == "__main__":
    unittest.main()
