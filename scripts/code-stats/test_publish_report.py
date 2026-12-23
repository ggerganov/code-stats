import csv
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import history_report
import pr_body
import publish_report

FIRST = "1" * 40
SECOND = "2" * 40
THIRD = "3" * 40


def metrics(nodes, edges, impact):
    return {
        "loc": nodes * 100,
        "nodes": nodes,
        "edges": edges,
        "cyclic_nodes": 0,
        "cyclic_edges": 0,
        "weak_components": 1,
        "cyclomatic_complexity": edges - nodes + 2,
        "mean_impact": impact,
        "max_impact": int(impact),
    }


def valid_data():
    return {
        "schema_version": 1,
        "base": FIRST,
        "head": SECOND,
        "merge_base": FIRST,
        "commits": 1,
        "entries": [
            {
                "role": "master+merge-base",
                "sha": FIRST,
                "committed_at": "2026-01-01T00:00:00Z",
                "subject": "base",
                "metrics": metrics(1, 0, 0.0),
                "unresolved_quoted_includes": 0,
            },
            {
                "role": "pr-head",
                "sha": SECOND,
                "committed_at": "2026-01-02T00:00:00Z",
                "subject": "feature",
                "metrics": metrics(2, 1, 0.5),
                "unresolved_quoted_includes": 0,
            },
        ],
    }


class PublishReportTest(unittest.TestCase):
    def assert_reduced_schema(self, data):
        self.assertEqual(data["schema_version"], 2)
        expected = set(history_report.CSV_FIELDS)
        for entry in data["entries"]:
            self.assertEqual(set(entry), expected)

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "matplotlib is required")
    def test_validate_and_render(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            output = root / "output"
            source.mkdir()
            source.joinpath("metrics.json").write_text(json.dumps(valid_data()))
            result = publish_report.main([
                "validate", str(source), str(output),
                "--head-sha", SECOND, "--base-sha", FIRST,
            ])
            self.assertEqual(result, 0)
            data = json.loads((output / "metrics.json").read_text())
            self.assert_reduced_schema(data)
            self.assertIsNone(data["entries"][-1]["function_cyclomatic_complexity"])
            with (output / "metrics.csv").open() as handle:
                reader = csv.DictReader(handle)
                self.assertEqual(reader.fieldnames, list(history_report.CSV_FIELDS))
            self.assertGreater((output / "plot.png").stat().st_size, 1000)
            fragment = root / "fragment.md"
            result = publish_report.main([
                "body", str(output / "metrics.json"), str(fragment),
                "--artifact-base-url", "https://raw.example/artifact",
                "--run-url", "https://example.invalid/run",
                "--commit-url", "https://example.invalid/commit/{commit}",
                "--metrics-doc-url", "https://example.invalid/docs/metrics.md",
            ])
            self.assertEqual(result, 0)
            report = fragment.read_text()
            self.assertIn(history_report.BEGIN, report)
            self.assertIn("Latest master → PR head", report)
            self.assertIn("Merge-base → PR head", report)
            self.assertIn("File cyclomatic[^file-cyclomatic]", report)
            self.assertIn("Function cyclomatic[^function-cyclomatic]", report)
            self.assertIn("https://example.invalid/docs/metrics.md#file-cyclomatic-complexity", report)
            self.assertIn("https://example.invalid/docs/metrics.md#function-cyclomatic-complexity", report)
            self.assertIn("https://raw.example/artifact/plot.png", report)
            self.assertNotIn("Mean impact", report)
            self.assertNotIn("| LOC |", report)
            self.assertLess(report.index("![File and function"), report.index("<details>"))
            self.assertLess(report.index("<details>"), report.index("| State | Commit |"))
            self.assertIn("<summary>Commit history (2 states)</summary>", report)
            self.assertNotIn("<details open", report)

    def test_schema_two_preserves_function_metric(self):
        data = valid_data()
        data["schema_version"] = 2
        for entry in data["entries"]:
            old = entry.pop("metrics")
            entry.pop("unresolved_quoted_includes")
            entry["file_cyclomatic_complexity"] = old["cyclomatic_complexity"]
            entry["function_cyclomatic_complexity"] = old["cyclomatic_complexity"] + 1
        cleaned = publish_report.clean_data(data)
        self.assert_reduced_schema(cleaned)
        for entry in cleaned["entries"]:
            self.assertEqual(
                entry["function_cyclomatic_complexity"],
                entry["file_cyclomatic_complexity"] + 1,
            )
        del data["entries"][0]["function_cyclomatic_complexity"]
        with self.assertRaises(ValueError):
            publish_report.clean_data(data)

    def test_rejects_stale_malformed_and_extra_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary)
            source.joinpath("metrics.json").write_text(json.dumps(valid_data()))
            with self.assertRaises(ValueError):
                publish_report.load_validated(source, THIRD, FIRST)
            with self.assertRaises(ValueError):
                publish_report.load_validated(source, SECOND, THIRD)
            source.joinpath("extra.txt").write_text("not allowed")
            with self.assertRaises(ValueError):
                publish_report.load_validated(source, SECOND, FIRST)
            source.joinpath("extra.txt").unlink()
            data = valid_data()
            data["entries"][0]["metrics"]["cyclomatic_complexity"] = -1
            source.joinpath("metrics.json").write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                publish_report.load_validated(source, SECOND, FIRST)

    def test_pr_body_replacement_preserves_other_text(self):
        fragment = f"{history_report.BEGIN}\nnew stats\n{history_report.END}\n"
        appended = pr_body.replace_block("Title\n\nOriginal text", fragment)
        self.assertTrue(appended.startswith("Title\n\nOriginal text"))
        self.assertIn("new stats", appended)
        original = f"Title\n{history_report.BEGIN}\nold stats\n{history_report.END}\nFooter"
        replaced = pr_body.replace_block(original, fragment)
        self.assertTrue(replaced.startswith("Title\n"))
        self.assertTrue(replaced.endswith("Footer"))
        self.assertIn("new stats", replaced)
        self.assertNotIn("old stats", replaced)
        with self.assertRaises(ValueError):
            pr_body.replace_block(f"{history_report.BEGIN}\nunterminated", fragment)
        with self.assertRaises(ValueError):
            pr_body.replace_block(fragment + fragment, fragment)


if __name__ == "__main__":
    unittest.main()
