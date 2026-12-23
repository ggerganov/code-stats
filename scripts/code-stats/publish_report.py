#!/usr/bin/env python3

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

import analyze_files
import history_report

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
ROLES = {"master", "merge-base", "master+merge-base", "pr-head"}
REQUIRED_METRICS = set(analyze_files.SUMMARY_METRICS) | {
    "loc",
    "weak_components",
    "max_impact",
}
CSV_FIELDS = [
    "role", "sha", "committed_at", "subject", "loc", "nodes", "edges",
    "cyclic_nodes", "cyclic_edges", "weak_components",
    "cyclomatic_complexity", "mean_impact", "max_impact",
    "unresolved_quoted_includes",
]


def clean_data(data, head_sha=None, base_sha=None):
    if data.get("schema_version") != 1:
        raise ValueError("unsupported metrics schema")
    for key in ("base", "head", "merge_base"):
        if not SHA_RE.fullmatch(data.get(key, "")):
            raise ValueError(f"invalid {key}")
    if head_sha and data["head"] != head_sha:
        raise ValueError("artifact head is stale")
    if base_sha and data["base"] != base_sha:
        raise ValueError("artifact base is stale")
    if not isinstance(data.get("commits"), int) or not 1 <= data["commits"] <= 100:
        raise ValueError("invalid history count")
    entries = data.get("entries")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 102:
        raise ValueError("invalid entries")
    clean_entries = []
    for entry in entries:
        if entry.get("role") not in ROLES or not SHA_RE.fullmatch(entry.get("sha", "")):
            raise ValueError("invalid entry identity")
        if not isinstance(entry.get("subject"), str) or len(entry["subject"]) > 500:
            raise ValueError("invalid entry subject")
        if not isinstance(entry.get("committed_at"), str):
            raise ValueError("invalid entry date")
        metrics = entry.get("metrics")
        if not isinstance(metrics, dict) or not REQUIRED_METRICS <= set(metrics):
            raise ValueError("missing metrics")
        clean_metrics = {}
        for key in REQUIRED_METRICS:
            value = metrics[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise ValueError(f"invalid metric: {key}")
            clean_metrics[key] = value
        unresolved = entry.get("unresolved_quoted_includes")
        if isinstance(unresolved, bool) or not isinstance(unresolved, int) or unresolved < 0:
            raise ValueError("invalid unresolved include count")
        clean_entries.append({
            "role": entry["role"],
            "sha": entry["sha"],
            "committed_at": entry["committed_at"],
            "subject": entry["subject"],
            "metrics": clean_metrics,
            "unresolved_quoted_includes": unresolved,
        })
    if clean_entries[-1]["role"] != "pr-head" or clean_entries[-1]["sha"] != data["head"]:
        raise ValueError("last entry must be the PR head")
    if data["merge_base"] not in {entry["sha"] for entry in clean_entries}:
        raise ValueError("merge-base is missing")
    return {
        "schema_version": 1,
        "base": data["base"],
        "head": data["head"],
        "merge_base": data["merge_base"],
        "commits": data["commits"],
        "entries": clean_entries,
    }


def load_validated(input_dir, head_sha=None, base_sha=None):
    input_dir = input_dir.resolve()
    files = [path for path in input_dir.rglob("*") if path.is_file() or path.is_symlink()]
    if len(files) != 1 or files[0].name != "metrics.json" or files[0].parent != input_dir:
        raise ValueError("artifact must contain only metrics.json")
    path = files[0]
    if path.is_symlink() or path.stat().st_size > 10_000_000:
        raise ValueError("invalid metrics artifact file")
    return clean_data(json.loads(path.read_text()), head_sha, base_sha)


def write_csv(path, entries):
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for entry in entries:
            writer.writerow({
                "role": entry["role"],
                "sha": entry["sha"],
                "committed_at": entry["committed_at"],
                "subject": entry["subject"],
                **{key: entry["metrics"].get(key) for key in CSV_FIELDS if key in entry["metrics"]},
                "unresolved_quoted_includes": entry["unresolved_quoted_includes"],
            })


class MetricAnalysis:
    def __init__(self, entries):
        self.entries = {}
        for entry in entries:
            self.entries.setdefault(entry["sha"], entry)

    def compare(self, before, after):
        old = self.entries[before]["metrics"]
        new = self.entries[after]["metrics"]
        return {
            "base": old,
            "head": new,
            "delta": {
                key: new[key] - old[key]
                for key in history_report.REPORT_METRICS
            },
        }


def validate(args):
    data = load_validated(args.input_dir, args.head_sha, args.base_sha)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.joinpath("metrics.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    write_csv(args.output_dir / "metrics.csv", data["entries"])
    history_report.write_plot(
        args.output_dir / "plot.png",
        data["entries"],
        data["merge_base"],
        data["head"],
        data["commits"],
    )


def body(args):
    data = clean_data(json.loads(args.input.read_text()))
    metadata = {
        "base": data["base"],
        "head": data["head"],
        "merge_base": data["merge_base"],
    }
    history_report.write_report(
        args.output,
        metadata,
        data["entries"],
        MetricAnalysis(data["entries"]),
        args.artifact_base_url,
        args.run_url,
        args.commit_url,
        data["commits"],
    )


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Validate and publish code-stats artifacts")
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate_parser = subparsers.add_parser("validate")
    validate_parser.add_argument("input_dir", type=Path)
    validate_parser.add_argument("output_dir", type=Path)
    validate_parser.add_argument("--head-sha", required=True)
    validate_parser.add_argument("--base-sha", required=True)
    body_parser = subparsers.add_parser("body")
    body_parser.add_argument("input", type=Path)
    body_parser.add_argument("output", type=Path)
    body_parser.add_argument("--artifact-base-url", required=True)
    body_parser.add_argument("--run-url", default="")
    body_parser.add_argument("--commit-url", default="")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.command == "validate":
            validate(args)
        else:
            body(args)
        return 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"publish_report: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
