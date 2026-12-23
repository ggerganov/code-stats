#!/usr/bin/env python3

import argparse
import concurrent.futures
import copy
import csv
import io
import json
import shlex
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
TRACKED_METRICS = ("file_cyclomatic_complexity", "function_cyclomatic_complexity")
IDENTITY_FIELDS = ("role", "sha", "committed_at", "subject")
CSV_FIELDS = (*IDENTITY_FIELDS, *TRACKED_METRICS)
SOURCE_SUFFIXES = {".c", ".C", ".cc", ".cpp", ".cxx"}
CALL_CACHE_VERSION = 1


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


def metric_value(record, metric):
    if metric in record:
        return record[metric]
    if metric == "file_cyclomatic_complexity":
        return record["metrics"]["cyclomatic_complexity"]
    if metric == "function_cyclomatic_complexity":
        calls = record.get("call_metrics")
        return calls["cyclomatic_complexity"] if calls else None
    raise KeyError(metric)


def write_compile_commands(root, path, include_dirs, source_dirs, object_root):
    entries = []
    include_dirs = include_dirs or (["include"] if (root / "include").is_dir() else [])
    for source_dir in source_dirs:
        for source in sorted((root / source_dir).rglob("*")):
            if not source.is_file() or source.suffix not in SOURCE_SUFFIXES:
                continue
            relative = source.relative_to(root)
            standard = "c17" if source.suffix == ".c" else "c++17"
            compiler = "cc" if source.suffix == ".c" else "c++"
            arguments = [compiler, f"-std={standard}"]
            for include_dir in include_dirs:
                directory = root / include_dir
                if directory.is_dir():
                    arguments.append(f"-I{directory}")
            arguments.extend([
                "-c",
                str(relative),
                "-o",
                str(object_root / relative.with_suffix(".o")),
            ])
            entries.append({
                "directory": str(root),
                "file": str(relative),
                "command": shlex.join(arguments),
            })
    path.write_text(json.dumps(entries, indent=2) + "\n")


def tree_id(repo, sha, directory):
    completed = subprocess.run(
        ["git", "rev-parse", "--verify", f"{sha}:{directory}"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    return completed.stdout.strip() if completed.returncode == 0 else None


def call_scope_key(repo, sha, include_dirs, call_source_dirs, libclang):
    directories = sorted(set(include_dirs) | set(call_source_dirs) | {"src"})
    trees = tuple((directory, tree_id(repo, sha, directory)) for directory in directories)
    return (
        CALL_CACHE_VERSION,
        libclang,
        tuple(include_dirs),
        tuple(call_source_dirs),
        trees,
    )


class Analysis:
    def __init__(self, repo, temporary, include_dirs, include_tests, libclang=None, call_source_dirs=("src",)):
        self.repo = repo
        self.temporary = temporary
        self.include_dirs = include_dirs
        self.include_tests = include_tests
        self.libclang = libclang
        self.call_source_dirs = call_source_dirs
        self.cache = {}
        self.call_cache = {}
        self.call_cache_hits = 0

    def analyze_file(self, entry):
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
        record = {
            **entry,
            "root": root,
            "snapshot": snapshot,
            "metrics": analyze_files.graph_metrics(snapshot["graph"]),
            "unresolved": snapshot["unresolved_quoted_includes"],
        }
        self.cache[sha] = record
        return record

    def analyze_call(self, entry, record):
        if not self.libclang or "call_metrics" in record:
            return record
        sha = entry["sha"]
        root = record["root"]
        import analyze_calls
        key = call_scope_key(
            self.repo,
            sha,
            self.include_dirs,
            self.call_source_dirs,
            self.libclang,
        )
        if key in self.call_cache:
            self.call_cache_hits += 1
            cached_snapshot, cached_metrics = self.call_cache[key]
            call_snapshot = copy.deepcopy(cached_snapshot)
            call_metrics = dict(cached_metrics)
        else:
            compile_commands = self.temporary / f"{sha}-compile-commands.json"
            write_compile_commands(
                root,
                compile_commands,
                self.include_dirs,
                self.call_source_dirs,
                self.temporary / "objects" / sha,
            )
            call_snapshot = analyze_calls.create_call_snapshot(
                root,
                compile_commands,
                self.libclang,
            )
            call_metrics = analyze_files.graph_metrics(call_snapshot["graph"])
            self.call_cache[key] = (copy.deepcopy(call_snapshot), dict(call_metrics))
        call_snapshot["root"] = str(root)
        record["call_snapshot"] = call_snapshot
        record["call_metrics"] = call_metrics
        return record

    def analyze(self, entry):
        cached = self.cache.get(entry["sha"])
        if cached is not None and (not self.libclang or "call_metrics" in cached):
            return cached
        record = self.analyze_file(entry)
        return self.analyze_call(entry, record)


def analyze_call_worker(repo, temporary, include_dirs, include_tests, libclang, call_source_dirs, entry):
    worker_root = Path(temporary) / "workers" / entry["sha"]
    worker_root.mkdir(parents=True, exist_ok=True)
    analysis = Analysis(
        repo,
        worker_root,
        include_dirs,
        include_tests,
        libclang,
        call_source_dirs,
    )
    return analysis.analyze(entry)


def display(value):
    if value is None:
        return "n/a"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def delta_cell(comparison, metric):
    before = comparison["base"][metric]
    after = comparison["head"][metric]
    delta = comparison["delta"][metric]
    if before is None or after is None or delta is None:
        return "n/a"
    return f"{display(before)} → {display(after)} ({delta:+})"


def artifact_url(base, path):
    return f"{base.rstrip('/')}/{path}" if base else path


def commit_link(sha, template):
    if template:
        return f"[`{sha[:7]}`]({template.format(commit=sha)})"
    return f"`{sha[:7]}`"


def definition_url(base, anchor):
    return f"{base.split('#', 1)[0]}#{anchor}"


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
    fig, axes = plt.subplots(1, 2, figsize=(14, 5))
    panels = (
        (axes[0], "file_cyclomatic_complexity", "File cyclomatic complexity", "tab:blue"),
        (axes[1], "function_cyclomatic_complexity", "Function cyclomatic complexity", "tab:green"),
    )
    for axis, metric, title, color in panels:
        values = [metric_value(record, metric) for record in records]
        plotted = [float("nan") if value is None else value for value in values]
        axis.plot(x, plotted, marker="o", color=color)
        for index, point_color in enumerate(colors):
            axis.scatter([x[index]], [plotted[index]], color=point_color, zorder=3)
        axis.set_xticks(x)
        axis.set_xticklabels(labels, rotation=45, ha="right", fontsize=8)
        axis.set_title(title)
        axis.set_ylabel("Complexity")
        axis.grid(True, alpha=0.25)
        axis.axvspan(len(records) - 0.5, len(records), color="tab:red", alpha=0.08)
        for index, record in enumerate(records):
            if record["sha"] == merge_base:
                axis.axvline(index, color="tab:orange", linestyle="--", alpha=0.5)
    fig.suptitle(f"Cyclomatic complexity: last {count} master commits + PR {head[:7]}", fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    fig.savefig(path, dpi=140)
    plt.close(fig)


def public_record(record):
    return {
        **{key: record[key] for key in IDENTITY_FIELDS},
        **{metric: metric_value(record, metric) for metric in TRACKED_METRICS},
    }


def compare_records(before, after):
    old = {metric: metric_value(before, metric) for metric in TRACKED_METRICS}
    new = {metric: metric_value(after, metric) for metric in TRACKED_METRICS}
    return {
        "base": old,
        "head": new,
        "delta": {
            metric: None if old[metric] is None or new[metric] is None else new[metric] - old[metric]
            for metric in TRACKED_METRICS
        },
    }


def comparison_row(label, comparison):
    return (
        f"| {label} | "
        + " | ".join(delta_cell(comparison, metric) for metric in TRACKED_METRICS)
        + " |"
    )


def write_report(path, metadata, records, artifact_base, run_url, commit_url, count, metrics_doc_url):
    by_sha = {}
    for record in records:
        by_sha.setdefault(record["sha"], record)
    latest_master = by_sha[metadata["base"]]
    merge_base = by_sha[metadata["merge_base"]]
    head = by_sha[metadata["head"]]
    latest_comparison = compare_records(latest_master, head)
    feature_comparison = compare_records(merge_base, head)
    lines = [
        BEGIN,
        "## Code stats",
        "",
        f"Last **{count}** first-parent master commits, merge-base, and current PR head. Only file and function cyclomatic complexity are tracked; these are review signals, not a composite quality score.",
        "",
        f"![File and function cyclomatic complexity]({artifact_url(artifact_base, 'plot.png')})",
        "",
        "| Comparison | File cyclomatic | Function cyclomatic |",
        "| --- | ---: | ---: |",
        comparison_row("Latest master → PR head", latest_comparison),
        comparison_row("Merge-base → PR head", feature_comparison),
        "",
        "<details>",
        f"<summary>Commit history ({len(records)} states)</summary>",
        "",
        "| State | Commit | File cyclomatic[^file-cyclomatic] | Function cyclomatic[^function-cyclomatic] |",
        "| --- | --- | ---: | ---: |",
    ]
    for record in records:
        lines.append(
            f"| {record['role']} | {commit_link(record['sha'], commit_url)} | "
            f"{display(metric_value(record, 'file_cyclomatic_complexity'))} | "
            f"{display(metric_value(record, 'function_cyclomatic_complexity'))} |"
        )
    lines.extend([
        "",
        "</details>",
        "",
        f"[CSV]({artifact_url(artifact_base, 'metrics.csv')}) · "
        f"[JSON]({artifact_url(artifact_base, 'metrics.json')})"
        + (f" · [Workflow run]({run_url})" if run_url else ""),
        "",
        f"[^file-cyclomatic]: [File cyclomatic complexity definition]({definition_url(metrics_doc_url, 'file-cyclomatic-complexity')})",
        f"[^function-cyclomatic]: [Function cyclomatic complexity definition]({definition_url(metrics_doc_url, 'function-cyclomatic-complexity')})",
        "",
        END,
    ])
    path.write_text("\n".join(lines) + "\n")


def write_csv(path, entries):
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for entry in entries:
            writer.writerow({
                **{key: entry[key] for key in IDENTITY_FIELDS},
                **{metric: metric_value(entry, metric) for metric in TRACKED_METRICS},
            })


def analyze_entries(analysis, entries, jobs):
    if not analysis.libclang or jobs == 1:
        return [analysis.analyze(entry) for entry in entries]
    records = [analysis.analyze_file(entry) for entry in entries]
    keys = [
        call_scope_key(
            analysis.repo,
            entry["sha"],
            analysis.include_dirs,
            analysis.call_source_dirs,
            analysis.libclang,
        )
        for entry in entries
    ]
    unique = {}
    for entry, key in zip(entries, keys):
        unique.setdefault(key, entry)
    if len(unique) == 1:
        return [analysis.analyze(entry) for entry in entries]
    with concurrent.futures.ProcessPoolExecutor(max_workers=jobs) as executor:
        futures = {
            key: executor.submit(
                analyze_call_worker,
                analysis.repo,
                analysis.temporary,
                analysis.include_dirs,
                analysis.include_tests,
                analysis.libclang,
                analysis.call_source_dirs,
                entry,
            )
            for key, entry in unique.items()
        }
        worker_records = {key: future.result() for key, future in futures.items()}
    for record, key in zip(records, keys):
        worker = worker_records[key]
        call_snapshot = copy.deepcopy(worker["call_snapshot"])
        call_snapshot["root"] = str(record["root"])
        record["call_snapshot"] = call_snapshot
        record["call_metrics"] = dict(worker["call_metrics"])
    analysis.call_cache = {
        key: (record["call_snapshot"], record["call_metrics"])
        for key, record in worker_records.items()
    }
    analysis.call_cache_hits = len(records) - len(unique)
    return records


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Report cyclomatic complexity for master history and a PR head")
    parser.add_argument("repo", type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--commits", type=int, default=10)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--include-dir", action="append", default=[])
    parser.add_argument("--include-tests", action="store_true")
    parser.add_argument("--save-snapshots", action="store_true")
    parser.add_argument("--calls", action="store_true")
    parser.add_argument("--libclang")
    parser.add_argument("--call-source-dir", action="append", default=[])
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--artifact-base-url", default="")
    parser.add_argument("--run-url", default="")
    parser.add_argument("--commit-url", default="")
    parser.add_argument("--metrics-doc-url", default="docs/metrics.md")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.calls and not args.libclang:
            raise ValueError("--calls requires --libclang")
        if args.libclang and not args.calls:
            raise ValueError("--libclang requires --calls")
        if not 1 <= args.jobs <= 16:
            raise ValueError("--jobs must be between 1 and 16")
        if not args.metrics_doc_url:
            raise ValueError("--metrics-doc-url must not be empty")
        repo = args.repo.resolve()
        metadata = collect_entries(repo, args.base, args.head, args.commits)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="code-stats-history-") as temporary:
            analysis = Analysis(
                repo,
                Path(temporary),
                args.include_dir,
                args.include_tests,
                args.libclang if args.calls else None,
                args.call_source_dir or ["src"],
            )
            records = analyze_entries(analysis, metadata["entries"], args.jobs)
            public = [public_record(record) for record in records]
            if args.save_snapshots:
                for record in records:
                    destination = args.output_dir / "snapshots" / f"{record['sha']}.json"
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_text(json.dumps(record["snapshot"], indent=2, sort_keys=True) + "\n")
                    if "call_snapshot" in record:
                        call_destination = args.output_dir / "snapshots" / f"{record['sha']}-calls.json"
                        call_destination.write_text(json.dumps(record["call_snapshot"], indent=2, sort_keys=True) + "\n")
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
                args.artifact_base_url,
                args.run_url,
                args.commit_url,
                args.commits,
                args.metrics_doc_url,
            )
        output = {
            "schema_version": 2,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "base": metadata["base"],
            "head": metadata["head"],
            "merge_base": metadata["merge_base"],
            "commits": args.commits,
            "entries": public,
        }
        args.output_dir.joinpath("metrics.json").write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")
        write_csv(args.output_dir / "metrics.csv", public)
        message = f"Analyzed {len(records)} states; report: {args.output_dir / 'report.md'}"
        if args.calls:
            message += f"; call graphs: {len(analysis.call_cache)}; cache hits: {analysis.call_cache_hits}; jobs: {args.jobs}"
        print(message)
        return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"history_report: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
