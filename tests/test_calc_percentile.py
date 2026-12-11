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
    def run_report(self, reports, extra_parameters=None, granularities=None, percentiles=None):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "input"
            all_reports = {"VOC": reports}
            all_reports.update(extra_parameters or {})
            for parameter_name, parameter_reports in all_reports.items():
                parameter = source / parameter_name
                parameter.mkdir(parents=True)
                for name, header, value in parameter_reports:
                    (parameter / name).write_text(
                        f"{header}\n\n{parameter_name} 1\n(24 hours/day processed)\n"
                        f"RECEPTOR\nx_km,y_km,VALUE\n647.741,5004.464,{value}\n",
                        encoding="utf-8",
                    )
            destination = root / "output"
            script = TEMPLATE.read_text(encoding="utf-8")
            for key, value in {
                "TPL_SOURCE_ROOT_LITERAL": repr(str(source)),
                "TPL_DESTINATION_ROOT_LITERAL": repr(str(destination)),
                "TPL_GRANULARITIES_LITERAL": repr(granularities or ["all"]),
                "TPL_PERCENTILES_LITERAL": repr(percentiles or [50]),
            }.items():
                script = script.replace("${" + key + "}", value)
            completed = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True, text=True, check=True,
            )
            output_path = next((destination / "VOC").rglob("percentile_*.csv"))
            summary = json.loads(completed.stdout)
            self.assertEqual(
                json.loads((destination / "percentile_summary.json").read_text(encoding="utf-8")),
                summary,
            )
            return output_path.read_text(encoding="utf-8"), summary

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
        self.assertEqual(summary["parameter_maximums"]["VOC"], 8.0)
        self.assertTrue(any("a.csv" in warning for warning in summary["warnings"]))

    def test_summary_maximum_uses_processed_inputs_across_periods_and_receptors(self):
        title = "1 HOUR AVERAGE CONCENTRATION VALUES AT EACH RECEPTOR"
        _, summary = self.run_report([
            ("2024_M01_D01_a.csv", f"{title} (g/m**3)", "-4\n1,2,-2"),
            ("2024_M01_D01_b.csv", f"{title} (g/m**3)", "-6\n1,2,-3"),
            ("2024_M01_D02_a.csv", f"{title} (g/m**3)", "-1\n1,2,-7"),
            ("2024_M01_D02_b.csv", f"{title} (Odour Units)", "1000\n1,2,1000"),
        ], extra_parameters={
            "NOX": [("2024_M01_D01_a.csv", title, "12\n1,2,30")],
            "EMPTY": [("2024_M01_D01_a.csv", title, "nan")],
        }, granularities=["daily"], percentiles=[50, 90])
        self.assertEqual(summary["parameter_maximums"], {
            "VOC": -1.0,
            "NOX": 30.0,
            "EMPTY": None,
        })
        self.assertIn("2024_M01_D02_b.csv", summary["skipped_files"])


if __name__ == "__main__":
    unittest.main()
