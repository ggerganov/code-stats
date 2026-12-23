# Architectural quality, minimally

## Idea

An implementation has structure: files include files, functions call functions, and components reference types and symbols. Represent that structure as a **directed graph**, then compare graphs before and after a change.

The goal is to review **complexity, structural integrity, and architectural quality**: unnecessary coupling, cycles, broad transitive impact, and unclear ownership. This is not a measure of correctness, performance, or beauty.

Use this loop:

1. Choose a graph and keep its scope fixed.
2. Snapshot the base and head.
3. Compare a few metrics.
4. Inspect added/removed edges and decide whether the structure is intentional.

There is deliberately **no composite score**. Feature growth can legitimately add nodes and edges; metrics identify review candidates, not verdicts.

## Graphs

| Graph | Meaning | Cost |
| --- | --- | --- |
| `files` | Internal C/C++ include dependencies | Fast; use on every PR |
| `calls` | Direct calls between defined project functions | Slower; requires libclang and a compilation database |
| Active includes, symbols/types | Other compiler-derived views | Future extractors can reuse the same metrics |

## Metrics

- **Nodes**: files, functions, or components.
- **Edges**: unique directed dependencies.
- **Cyclic nodes/edges**: participants in directed dependency cycles.
- **Cyclomatic**: `edges − nodes + 2 × weakly connected components`. It uses the underlying undirected graph, so multiple paths can increase it without directed cycles.
- **Mean impact**: average number of transitive dependents of a node.

JSON also contains weak-component count, maximum impact, and added/removed samples. Compare deltas; do not treat a lower number as automatically better.

## C and C++ file graphs

The script discovers `.c`, `.h`, `.cc`, `.cpp`, `.cxx`, `.hpp`, `.hh`, and `.hxx` files. It uses only the Python standard library.

For a C project:

```sh
python3 scripts/code-stats/analyze_files.py snapshot /path/to/c-project \
  --output /tmp/c-base.json
python3 scripts/code-stats/analyze_files.py snapshot /path/to/c-project-head \
  --output /tmp/c-head.json
python3 scripts/code-stats/analyze_files.py compare /tmp/c-base.json /tmp/c-head.json \
  --output /tmp/c-comparison.json
```

For a C++ project, use the same commands:

```sh
python3 scripts/code-stats/analyze_files.py snapshot /path/to/cpp-project \
  --output /tmp/cpp-base.json
python3 scripts/code-stats/analyze_files.py snapshot /path/to/cpp-project-head \
  --output /tmp/cpp-head.json
python3 scripts/code-stats/analyze_files.py compare /tmp/cpp-base.json /tmp/cpp-head.json
```

Use `--include-dir PATH` for project-specific header locations and `--include-tests` to include tests. By default, VCS, build, vendor, and test directories are excluded. Base and head must use the same scope.

## Optional precise C/C++ call graphs

Generate a compilation database, then extract direct calls with libclang:

```sh
cmake -S /path/to/cpp-project -B /path/to/build \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
python3 scripts/code-stats/analyze_calls.py /path/to/cpp-project \
  --compile-commands /path/to/build/compile_commands.json \
  --libclang /path/to/libclang.so \
  --output /tmp/cpp-calls.json
```

This needs the optional `libclang` Python bindings. Use `--system-include PATH` if system-header detection is insufficient. Compare two call snapshots with the same `analyze_files.py compare` command and equivalent build settings.

## Extend without redesigning

An extractor emits `kind`, `root`, `scope`, and `graph: {nodes, edges}`. Nodes can be names or `{id, name}` objects; edges are `[from, to]`. The existing metrics and comparison work for any such graph. New metrics belong in `graph_metrics` and `SUMMARY_METRICS`.

Run the focused tests:

```sh
python3 -m unittest discover -s scripts/code-stats -v
```

Set `ANALYZE_LIBCLANG` to also run the optional C and C++ libclang tests.
