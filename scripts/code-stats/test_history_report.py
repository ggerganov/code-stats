import csv
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import history_report


class HistoryReportTest(unittest.TestCase):
    def git(self, repo, *args):
        return subprocess.run(
            ["git", *args], cwd=repo, check=True, capture_output=True, text=True
        ).stdout.strip()

    def write(self, repo, relative, text):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def commit(self, repo, message):
        self.git(repo, "add", "-A")
        self.git(
            repo,
            "-c", "user.name=Code Stats",
            "-c", "user.email=code-stats@example.invalid",
            "commit", "-m", message,
        )
        return self.git(repo, "rev-parse", "HEAD")

    def assert_reduced_schema(self, data):
        self.assertEqual(data["schema_version"], 2)
        expected = set(history_report.CSV_FIELDS)
        for entry in data["entries"]:
            self.assertEqual(set(entry), expected)

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "matplotlib is required")
    def test_history_and_pr_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo = root / "repo"
            repo.mkdir()
            self.git(repo, "init", "-b", "master")
            self.write(repo, "include/a.h", "#pragma once\n")
            self.write(repo, "src/a.cpp", '#include "a.h"\nint a() { return 1; }\n')
            first = self.commit(repo, "add a")
            self.write(repo, "include/b.h", '#pragma once\n#include "a.h"\n')
            self.write(repo, "src/b.cpp", '#include "b.h"\nint b() { return 2; }\n')
            base = self.commit(repo, "add b")
            self.write(repo, "include/b.h", '#pragma once\n#include "a.h"\n#include "c.h"\n')
            self.write(repo, "include/c.h", '#pragma once\n#include "b.h"\n')
            self.write(repo, "src/c.cpp", '#include "b.h"\n#include "c.h"\nint c() { return 3; }\n')
            head = self.commit(repo, "add c and a header cycle")
            output = root / "output"
            result = history_report.main([
                str(repo),
                "--base", base,
                "--head", head,
                "--commits", "2",
                "--output-dir", str(output),
                "--include-dir", "include",
                "--include-dir", "src",
                "--include-tests",
                "--artifact-base-url", "https://example.invalid/artifacts",
                "--run-url", "https://example.invalid/run",
                "--commit-url", "https://example.invalid/commit/{commit}",
                "--metrics-doc-url", "https://example.invalid/docs/metrics.md",
            ])
            self.assertEqual(result, 0)
            data = json.loads((output / "metrics.json").read_text())
            self.assertEqual(data["base"], base)
            self.assertEqual(data["head"], head)
            self.assertEqual(data["merge_base"], base)
            self.assertEqual(len(data["entries"]), 3)
            self.assertEqual(data["entries"][0]["sha"], first)
            self.assertEqual(data["entries"][-1]["role"], "pr-head")
            self.assert_reduced_schema(data)
            metrics = data["entries"][-1]
            self.assertEqual(metrics["file_cyclomatic_complexity"], 3)
            self.assertIsNone(metrics["function_cyclomatic_complexity"])
            with (output / "metrics.csv").open() as handle:
                reader = csv.DictReader(handle)
                self.assertEqual(reader.fieldnames, list(history_report.CSV_FIELDS))
                self.assertEqual(len(list(reader)), 3)
            report = (output / "report.md").read_text()
            self.assertIn(history_report.BEGIN, report)
            self.assertIn(history_report.END, report)
            self.assertIn("Latest master → PR head", report)
            self.assertIn("Merge-base → PR head", report)
            self.assertIn("File cyclomatic[^file-cyclomatic]", report)
            self.assertIn("Function cyclomatic[^function-cyclomatic]", report)
            self.assertIn("https://example.invalid/docs/metrics.md#file-cyclomatic-complexity", report)
            self.assertIn("https://example.invalid/docs/metrics.md#function-cyclomatic-complexity", report)
            self.assertIn("https://example.invalid/artifacts/plot.png", report)
            self.assertNotIn("Mean impact", report)
            self.assertNotIn("| LOC |", report)
            self.assertLess(report.index("![File and function"), report.index("<details>"))
            self.assertLess(report.index("<details>"), report.index("| State | Commit |"))
            self.assertIn("<summary>Commit history (3 states)</summary>", report)
            self.assertNotIn("<details open", report)
            self.assertGreater((output / "plot.png").stat().st_size, 1000)

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "matplotlib is required")
    @unittest.skipUnless(os.environ.get("ANALYZE_LIBCLANG"), "set ANALYZE_LIBCLANG to run call graph tests")
    def test_function_cyclomatic_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo = root / "repo"
            repo.mkdir()
            self.git(repo, "init", "-b", "master")
            self.write(repo, "include/a.h", "#pragma once\nint a();\n")
            self.write(repo, "src/a.cpp", '#include "a.h"\nint a() { return 1; }\n')
            self.write(repo, "src/main.cpp", '#include "a.h"\nint main() { return a(); }\n')
            base = self.commit(repo, "add base calls")
            self.write(repo, "include/b.h", "#pragma once\nint b();\n")
            self.write(repo, "src/b.cpp", '#include "b.h"\n#include "a.h"\nint b() { return a(); }\n')
            self.write(repo, "src/main.cpp", '#include "a.h"\n#include "b.h"\nint main() { return a() + b(); }\n')
            head = self.commit(repo, "add direct calls")
            output = root / "output"
            result = history_report.main([
                str(repo),
                "--base", base,
                "--head", head,
                "--commits", "2",
                "--output-dir", str(output),
                "--include-dir", "include",
                "--include-dir", "src",
                "--calls",
                "--libclang", os.environ["ANALYZE_LIBCLANG"],
                "--jobs", "2",
                "--metrics-doc-url", "https://example.invalid/docs/metrics.md",
            ])
            self.assertEqual(result, 0)
            data = json.loads((output / "metrics.json").read_text())
            self.assert_reduced_schema(data)
            self.assertEqual(len(data["entries"]), 2)
            base_metrics = data["entries"][0]
            head_metrics = data["entries"][-1]
            self.assertEqual(base_metrics["file_cyclomatic_complexity"], 1)
            self.assertEqual(base_metrics["function_cyclomatic_complexity"], 1)
            self.assertEqual(head_metrics["file_cyclomatic_complexity"], 2)
            self.assertEqual(head_metrics["function_cyclomatic_complexity"], 2)
            report = (output / "report.md").read_text()
            self.assertIn("Function cyclomatic[^function-cyclomatic]", report)
            self.assertIn("#function-cyclomatic-complexity", report)
            self.assertGreater((output / "plot.png").stat().st_size, 1000)

    def test_compile_commands_use_c_and_cpp_compilers(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.write(root, "include/a.h", "#pragma once\n")
            self.write(root, "src/a.c", '#include "a.h"\nint a(void) { return 1; }\n')
            self.write(root, "src/b.cpp", '#include "a.h"\nint b() { return 2; }\n')
            self.write(root, "src/upper.C", '#include "a.h"\nint upper() { return 3; }\n')
            output = root / "compile_commands.json"
            history_report.write_compile_commands(
                root,
                output,
                ["include"],
                ["src"],
                root / "objects",
            )
            entries = json.loads(output.read_text())
            commands = {entry["file"]: entry["command"] for entry in entries}
            self.assertTrue(commands["src/a.c"].startswith("cc -std=c17"))
            self.assertTrue(commands["src/b.cpp"].startswith("c++ -std=c++17"))
            self.assertTrue(commands["src/upper.C"].startswith("c++ -std=c++17"))

    def test_identical_call_scope_uses_cache(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo = root / "repo"
            repo.mkdir()
            self.git(repo, "init", "-b", "master")
            self.write(repo, "include/a.h", "#pragma once\nint a();\n")
            self.write(repo, "src/main.cpp", '#include "a.h"\nint main() { return a(); }\n')
            self.write(repo, "README.md", "first\n")
            first = self.commit(repo, "first")
            self.write(repo, "README.md", "second\n")
            second = self.commit(repo, "documentation only")
            work = root / "work"
            work.mkdir()
            analysis = history_report.Analysis(
                repo,
                work,
                ["include", "src"],
                False,
                "fake-libclang",
                ["src"],
            )
            snapshot = {
                "version": 1,
                "kind": "calls",
                "root": "",
                "scope": {"mode": "test"},
                "graph": {"nodes": [], "edges": []},
            }
            with mock.patch("analyze_calls.create_call_snapshot", return_value=snapshot) as create:
                first_record = analysis.analyze({"sha": first, "role": "master"})
                second_record = analysis.analyze({"sha": second, "role": "pr-head"})
            self.assertEqual(create.call_count, 1)
            self.assertEqual(analysis.call_cache_hits, 1)
            self.assertEqual(first_record["call_snapshot"]["root"], str(first_record["root"]))
            self.assertEqual(second_record["call_snapshot"]["root"], str(second_record["root"]))
            self.assertEqual(second_record["call_metrics"]["cyclomatic_complexity"], 0)

    def test_rejects_nonpositive_history_count(self):
        with self.assertRaises(ValueError):
            history_report.collect_entries(Path("."), "HEAD", "HEAD", 0)


if __name__ == "__main__":
    unittest.main()
