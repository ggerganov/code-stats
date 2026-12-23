# Issue tracker and code stats

A small C++17 issue-tracking CLI used to prototype architecture metrics on real pull requests.

## Build and test

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Debug
cmake --build build -j2
ctest --test-dir build --output-on-failure
```

## Use

```sh
./build/issue-tracker --db issues.db add "First issue" "Issue description"
./build/issue-tracker --db issues.db list
./build/issue-tracker --db issues.db search "first"
./build/issue-tracker --db issues.db export issues.txt
./build/issue-tracker --db issues.db show 1
./build/issue-tracker --db issues.db priority 1 high
./build/issue-tracker --db issues.db close 1
```

Issues persist in a simple text database with open/closed status and low, medium, or high priority. Search is case-insensitive across titles and descriptions. The export command writes a plain-text report. Existing databases without priorities remain readable and default to medium. The default path is `issues.db` in the current directory.

## Architecture metrics

The reusable analyzers and their guide are in [scripts/code-stats](scripts/code-stats/README.md). The CI workflow computes historical and PR-head metrics and updates the PR description with tables and plots.

### CI reporting

- `code-stats-compute` runs on PR open, reopen, and synchronization. It uses the default-branch analyzer with read-only permissions; PR build and test code is not executed.
- Public repositories must explicitly allow `pull_request_target` for `.github/workflows/code-stats-compute.yml` in an Actions event policy. No other workflow needs that exception.
- `code-stats-publish` runs after a successful compute run. It validates the JSON, regenerates the CSV, plot, and Markdown, publishes them on a `gg/code-stats-pr-N` artifact branch, and updates only the marked stats block in the PR description.
- The history length defaults to 10 first-parent master commits. Set the `CODE_STATS_HISTORY` repository variable to change it.
- Plot URLs use immutable commit SHAs on `raw.githubusercontent.com`. Public repositories are required for anonymous image rendering.
- Out-of-order or stale head/base runs are skipped. A new PR push triggers a fresh computation.
- Artifact branches are retained so images in old PR descriptions remain available.

Run the same report locally:

```sh
python3 scripts/code-stats/history_report.py . \
  --base origin/master --head HEAD --commits 10 \
  --output-dir /tmp/code-stats-report \
  --include-dir include --include-dir src --include-dir tests --include-tests
```
