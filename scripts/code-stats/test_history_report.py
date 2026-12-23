import csv
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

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
            ])
            self.assertEqual(result, 0)
            data = json.loads((output / "metrics.json").read_text())
            self.assertEqual(data["base"], base)
            self.assertEqual(data["head"], head)
            self.assertEqual(data["merge_base"], base)
            self.assertEqual(len(data["entries"]), 3)
            self.assertEqual(data["entries"][0]["sha"], first)
            self.assertEqual(data["entries"][-1]["role"], "pr-head")
            metrics = data["entries"][-1]["metrics"]
            self.assertEqual(metrics["loc"], 13)
            self.assertEqual(metrics["nodes"], 6)
            self.assertEqual(metrics["edges"], 7)
            self.assertEqual(metrics["cyclic_nodes"], 2)
            self.assertEqual(metrics["cyclic_edges"], 2)
            self.assertEqual(metrics["weak_components"], 1)
            self.assertEqual(metrics["cyclomatic_complexity"], 3)
            with (output / "metrics.csv").open() as handle:
                self.assertEqual(len(list(csv.DictReader(handle))), 3)
            report = (output / "report.md").read_text()
            self.assertIn(history_report.BEGIN, report)
            self.assertIn(history_report.END, report)
            self.assertIn("Latest master → PR head", report)
            self.assertIn("Merge-base → PR head", report)
            self.assertIn("https://example.invalid/artifacts/plot.png", report)
            self.assertGreater((output / "plot.png").stat().st_size, 1000)

    def test_rejects_nonpositive_history_count(self):
        with self.assertRaises(ValueError):
            history_report.collect_entries(Path("."), "HEAD", "HEAD", 0)


if __name__ == "__main__":
    unittest.main()
