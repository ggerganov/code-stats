#!/usr/bin/env python3

import argparse
import csv
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import analyze_files

BEGIN = "<!-- CODE_STATS_BEGIN -->"
END = "<!-- CODE_STATS_END -->"
REPORT_METRICS = ("loc", *analyze_files.SUMMARY_METRICS)


def git(repo, arguments, text=True):
    completed = subprocess.run(
        ["git", *arguments], cwd=repo, capture_output=True, text=text, check=True
    )
    return completed.stdout


def resolve(repo, revision):
    return git(repo, ["rev-parse", revision]).strip()


def commit_info(repo, commit):
    fields = git(repo, ["show", "-s", "--format=%H%x09%cI%x09%s", commit]).strip().split("\t", 2)
    return {"sha": fields[0], "committed_at": fields[1], "subject": fields[2]}


def collect_entries(repo, base, head, count):
    if count < 1:
        raise ValueError("--commits must be positive")
    base = resolve(repo, base)
    head = resolve(repo, head)
    merge_base = git(repo, ["merge-base", base, head]).strip()
    master = git(repo, ["rev-list", "--first-parent", "-n", str(count), base]).splitlines()
    master.reverse()
    shas = []
    if merge_base not in master:
        shas.append(merge_base)
    shas.extend(master)
    shas.append(head)
    entries = []
    for index, sha in enumerate(shas):
        role = "master"
        if sha == merge_base:
            role = "master+merge-base" if sha in master else "merge-base"
        if index == len(shas) - 1:
            role = "pr-head"
        entries.append({"role": role, **commit_info(repo, sha)})
    return {
        "base": base,
        "head": head,
        "merge_base": merge_base,
        "master": master,
        "entries": entries,
    }


class Analysis:
    def __init__(self, repo, temporary, include_dirs, include_tests):
        self.repo = repo
        self.temporary = temporary
        self.include_dirs = include_dirs
        self.include_tests = include_tests
        self.cache = {}

    def analyze(self, entry):
        sha = entry["sha"]
        if sha in self.cache:
            return self.cache[sha]
        root = self.temporary / sha
        root.mkdir()
        archive = git(self.repo, ["archive", sha], text=False)
        with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
            bundle.extractall(root, filter="data")
        snapshot = analyze_files.create_file_snapshot(
            root,
            include_dirs=self.include_dirs,
            include_tests=self.include_tests,
        )
        loc = 0
        for relative in snapshot["graph"]["nodes"]:
            text = (root / relative).read_text(encoding="utf-8", errors="replace")
            text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
            text = re.sub(r"//[^\n]*", "", text)
            loc += sum(bool(line.strip()) for line in text.splitlines())
        record = {
            **entry,
            "root": root,
            "snapshot": snapshot,
            "metrics": analyze_files.graph_metrics(snapshot["graph"]),
            "unresolved": snapshot["unresolved_quoted_includes"],
        }
        record["metrics"]["loc"] = loc
        self.cache[sha] = record
        return record

    def compare(self, before, after):
        comparison = analyze_files.compare_snapshots(
            self.cache[before]["snapshot"], self.cache[after]["snapshot"]
        )["graph"]
        for key in ("loc",):
            comparison["base"][key] = self.cache[before]["metrics"][key]
            comparison["head"][key] = self.cache[after]["metrics"][key]
            comparison["delta"][key] = comparison["head"][key] - comparison["base"][key]
        return comparison


def display(value):
    if value is None:
        return "n/a"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def delta_cell(comparison, metric):
    before = comparison["base"][metric]
    after = comparison["head"][metric]
    delta = comparison["delta"][metric]
    return f"{display(before)} → {display(after)} ({delta:+})"


def artifact_url(base, path):
    return f"{base.rstrip('/')}/{path}" if base else path


def commit_link(sha, template):
    if template:
        return f"[`{sha[:7]}`]({template.format(commit=sha)})"
    return f"`{sha[:7]}`"


def write_plot(path, records, merge_base, head, count):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as error:
        raise ValueError("matplotlib is required for plot generation") from error
    labels = []
    colors = []
    for record in records:
        role = record["role"]
        if role == "pr-head":
            labels.append(f"PR\n{record['sha'][:7]}")
            colors.append("tab:red")
        elif "merge-base" in role:
            labels.append(f"base\n{record['sha'][:7]}")
            colors.append("tab:orange")
        else:
            labels.append(record["sha"][:7])
            colors.append("tab:blue")
    x = list(range(len(records)))
    fig, axes = plt.subplots(3, 2, figsize=(16, 11))
    panels = (
        (axes[0, 0], (("nodes", "Nodes", "tab:blue"), ("edges", "Edges", "tab:green")), "Files and dependencies"),
        (axes[0, 1], (("loc", "LOC", "tab:orange"),), "Non-comment lines of code"),
        (axes[1, 0], (("cyclic_nodes", "Cyclic nodes", "tab:red"), ("cyclic_edges", "Cyclic edges", "tab:orange")), "Directed cycles"),
        (axes[1, 1], (("cyclomatic_complexity", "Cyclomatic", "tab:purple"),), "Cyclomatic complexity"),
        (axes[2, 0], (("mean_impact", "Mean impact", "tab:brown"),), "Mean transitive impact"),
        (axes[2, 1], (("max_impact", "Max impact", "tab:red"),), "Maximum transitive impact"),
    )
    for axis, series, title in panels:
        for metric, label, color in series:
            values = [record["metrics"][metric] for record in records]
            axis.plot(x, values, marker="o", label=label, color=color)
            for index, point_color in enumerate(colors):
                axis.scatter([x[index]], [values[index]], color=point_color, zorder=3)
        axis.set_xticks(x)
        axis.set_xticklabels(labels, rotation=45, ha="right", fontsize=8)
        axis.set_title(title)
        axis.grid(True, alpha=0.25)
        axis.legend(fontsize=8)
        axis.axvspan(len(records) - 0.5, len(records), color="tab:red", alpha=0.08)
        for index, record in enumerate(records):
            if record["sha"] == merge_base:
                axis.axvline(index, color="tab:orange", linestyle="--", alpha=0.5)
    fig.suptitle(f"Code stats: last {count} master commits + PR {head[:7]}", fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(path, dpi=140)
    plt.close(fig)


def public_record(record, previous, analysis):
    result = {
        "role": record["role"],
        "sha": record["sha"],
        "committed_at": record["committed_at"],
        "subject": record["subject"],
        "metrics": record["metrics"],
        "unresolved_quoted_includes": record["unresolved"],
    }
    if previous is not None:
        comparison = analysis.compare(previous["sha"], record["sha"])
        result["changes"] = {
            key: comparison[key]
            for key in ("added_nodes", "removed_nodes", "added_edges", "removed_edges")
        }
    return result


def comparison_row(label, comparison):
    return (
        f"| {label} | "
        + " | ".join(delta_cell(comparison, metric) for metric in REPORT_METRICS)
        + " |"
    )


def write_report(path, metadata, records, analysis, artifact_base, run_url, commit_url, count):
    by_sha = {}
    for record in records:
        by_sha.setdefault(record["sha"], record)
    latest_master = by_sha[metadata["base"]]
    merge_base = by_sha[metadata["merge_base"]]
    head = by_sha[metadata["head"]]
    latest_comparison = analysis.compare(latest_master["sha"], head["sha"])
    feature_comparison = analysis.compare(merge_base["sha"], head["sha"])
    lines = [
        BEGIN,
        "## Code stats",
        "",
        f"Last **{count}** first-parent master commits, merge-base, and current PR head. Metrics are review signals, not a composite quality score.",
        "",
        "| State | Commit | LOC | Nodes | Edges | Cyclic nodes | Cyclic edges | Cyclomatic | Mean impact |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for record in records:
        metrics = record["metrics"]
        lines.append(
            f"| {record['role']} | {commit_link(record['sha'], commit_url)} | "
            f"{metrics['loc']} | {metrics['nodes']} | {metrics['edges']} | {metrics['cyclic_nodes']} | "
            f"{metrics['cyclic_edges']} | {metrics['cyclomatic_complexity']} | "
            f"{display(metrics['mean_impact'])} |"
        )
    lines.extend([
        "",
        "| Comparison | LOC | Nodes | Edges | Cyclic nodes | Cyclic edges | Cyclomatic | Mean impact |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        comparison_row("Latest master → PR head", latest_comparison),
        comparison_row("Merge-base → PR head", feature_comparison),
        "",
        f"![Code stats over time]({artifact_url(artifact_base, 'plot.png')})",
        "",
        f"[CSV]({artifact_url(artifact_base, 'metrics.csv')}) · "
        f"[JSON]({artifact_url(artifact_base, 'metrics.json')})"
        + (f" · [Workflow run]({run_url})" if run_url else ""),
        "",
        END,
    ])
    path.write_text("\n".join(lines) + "\n")


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Report code metrics for master history and a PR head")
    parser.add_argument("repo", type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--commits", type=int, default=10)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--include-dir", action="append", default=[])
    parser.add_argument("--include-tests", action="store_true")
    parser.add_argument("--save-snapshots", action="store_true")
    parser.add_argument("--artifact-base-url", default="")
    parser.add_argument("--run-url", default="")
    parser.add_argument("--commit-url", default="")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        repo = args.repo.resolve()
        metadata = collect_entries(repo, args.base, args.head, args.commits)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="code-stats-history-") as temporary:
            analysis = Analysis(repo, Path(temporary), args.include_dir, args.include_tests)
            records = [analysis.analyze(entry) for entry in metadata["entries"]]
            public = []
            previous = None
            for record in records:
                public.append(public_record(record, previous, analysis))
                previous = record
                if args.save_snapshots:
                    destination = args.output_dir / "snapshots" / f"{record['sha']}.json"
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_text(json.dumps(record["snapshot"], indent=2, sort_keys=True) + "\n")
            write_plot(
                args.output_dir / "plot.png",
                records,
                metadata["merge_base"],
                metadata["head"],
                args.commits,
            )
            write_report(
                args.output_dir / "report.md",
                metadata,
                records,
                analysis,
                args.artifact_base_url,
                args.run_url,
                args.commit_url,
                args.commits,
            )
        output = {
            "schema_version": 1,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "base": metadata["base"],
            "head": metadata["head"],
            "merge_base": metadata["merge_base"],
            "commits": args.commits,
            "entries": public,
        }
        args.output_dir.joinpath("metrics.json").write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")
        fields = [
            "role", "sha", "committed_at", "subject", "loc", "nodes", "edges",
            "cyclic_nodes", "cyclic_edges", "weak_components",
            "cyclomatic_complexity", "mean_impact", "max_impact",
            "unresolved_quoted_includes",
        ]
        with args.output_dir.joinpath("metrics.csv").open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            for record in public:
                writer.writerow({
                    "role": record["role"],
                    "sha": record["sha"],
                    "committed_at": record["committed_at"],
                    "subject": record["subject"],
                    **{key: record["metrics"].get(key) for key in fields if key in record["metrics"]},
                    "unresolved_quoted_includes": record["unresolved_quoted_includes"],
                })
        print(f"Analyzed {len(records)} states; report: {args.output_dir / 'report.md'}")
        return 0
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f"history_report: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
