# DAWScanner

**A local-first library for your FL Studio and Logic projects.**

Point it at the folders where your projects live. DAWScanner reads the project files themselves — the `.flp` binary and Logic's `.logicx` bundles — and gives you a searchable, playable, organised overview of everything you ever made, without opening your DAW.

![The library](docs/screenshots/library.png)

<p align="center"><img src="docs/screenshots/demo.gif" alt="A short walk through the app" width="900"></p>

## The problem

After a few years of producing, a project folder looks like this:

```
beat_final.flp
beat_final2.flp
beat_final_FINAL.flp
nieuwe ideetje 3.flp
```

Your DAW's browser shows a file tree. It cannot answer the questions that actually matter:

- Which of my 900 projects are amapiano around 112 BPM?
- Which ones use Serum, and which ones open with three missing samples?
- Where is the render that belongs to this project? Are there duplicates of this file?
- What did I finish, what still needs a mix, and what have I not listened to in a year?

The information is already inside each project file. Nothing reads it.

## What DAWScanner does

DAWScanner parses the project files directly, builds a SQLite index, and serves a local web UI on `127.0.0.1`. No account, no cloud, no analytics, no runtime dependencies.

| | |
|---|---|
| **Index & search** | Every project with title, BPM, category, plugins and sample status. Query syntax (`bpm:>120`, `cat:Amapiano`, `plugin:Serum`, `missing:yes`, `label:`) plus instant filters, sorting and version grouping. |
| **Audition** | Play the render sitting next to a project, or the project's own timeline. Review and shuffle modes turn judging a backlog of old beats into something you actually do. |
| **Render studio** | Batch render whole songs, single tracks, or stems — raw or through the project's effects — for another DAW, driven through FL Studio. Your project files are never modified. |
| **Clean up** | Missing samples with relinking, duplicate `.flp` files, unused audio, and audio-by-length for finding the one-shots you never named. |
| **Release** | A release agenda, beatpacks with a feedback link you can send to artists, and splitting sheets. |
| **Sharing** | Zip a project with its render and samples for WeTransfer, or open an album another producer sent you. Nothing goes through a service of ours. |

### Screenshots

| Project detail | Render studio |
|---|---|
| ![Project detail](docs/screenshots/project-detail.png) | ![Render studio](docs/screenshots/render-studio.png) |

| Insights | Missing samples |
|---|---|
| ![Insights](docs/screenshots/insights.png) | ![Missing samples](docs/screenshots/missing-samples.png) |

## How it works

```
your folders ──► scan_manager (own process) ──► indexer ──► index.db (SQLite)
                                                     │
                                        flp_parse ───┘  reads the binary format
                                                     │
                          browser ◄── server.py (http.server, 127.0.0.1) ◄── web/ (vanilla JS)
                                                     │
                                       engine/ ──────┘  renders through FL Studio
```

| Module | Responsibility |
|---|---|
| `flp_parse.py` | Reads FL Studio's binary project format: title, author, genre, tempo, PPQ, channels, patterns, plugins, sample references, comments. |
| `logic_parse.py` | Reads `.logicx` bundles (project info, tempo map) and the audio inside them. |
| `indexer.py` | SQLite schema, migrations, incremental scanning, search, duplicates, missing samples. |
| `scan_manager.py` | Runs scans in their own process so a slow share or a crash never blocks the UI. |
| `server.py` | The HTTP layer: 175 endpoints, loopback-only, same-origin checks on every write. |
| `engine/` | Render jobs through FL Studio's command line, including per-track solo copies. |
| `web/` | The interface: plain JavaScript and CSS, no build step, Dutch and English. |
| `knowledge-graph/` | The architecture as data — modules, routes, tables, decisions and their invariants. A test fails when the graph and the code disagree. |

### Engineering notes

- **~30,000 lines of Python, ~31,000 lines of front end, 720 tests, zero third-party runtime dependencies.** The only requirement is Python 3.10+ and a browser.
- **Incremental scans** keyed on path, size and mtime: a second scan of a 9,000-project library only re-reads what changed.
- **Scanning survives the app.** It runs in a background process, so you can close the browser, restart the server or shut the laptop and the index is still updated when you come back.
- **Writes are guarded.** Every mutating endpoint checks the request origin; file pickers and launches require a loopback client. Nothing is ever silently moved, renamed or deleted.
- **The knowledge graph is tested.** `tests/test_knowledge_graph.py` fails when a module, route or table exists in the code but not in the architecture map, so documentation cannot drift away quietly.

## Install

### Download

**[Download the latest release →](https://github.com/DutchPuma/DAWScanner/releases/latest)** — or open the **[download page](https://dutchpuma.github.io/DAWScanner/)** for the files per platform and what macOS asks at the first launch.

- macOS (Apple Silicon) — `DAWScanner-macOS-arm64.dmg`
- Windows (x64) — `DAWScanner-64bit.exe`
- Linux (amd64, Debian/Ubuntu/Mint) — `dawscanner_<version>_amd64.deb`

The macOS build is ad-hoc signed: on a Mac other than the one it was built on, right-click the app and choose **Open** the first time, or run `xattr -dr com.apple.quarantine "/Applications/DAWScanner.app"`.

Builds are produced with `Build DAWScanner.command` (macOS), `python3.12 mkapp.py --target windows` on Windows, and `./packaging/deb/build.sh` (Linux, in Docker on amd64). All three land in `dist/` and come from the same source tree.

### From source

```bash
git clone <this repo>
cd DAWScanner
python3.12 server.py --open      # macOS may ship 3.9 as python3; the app needs 3.10+
```

Options: `--port 9000`, `--db /path/to/index.db`, `--host 127.0.0.1`, `--no-open`, `--window`.

The test suite:

```bash
python3.12 -m unittest discover -s tests -t .
```

## What it reads from a project

FL Studio: title, author, genre, comments, tempo, FL Studio version, PPQ, channel and pattern names, plugins (`Serum`, `Kontakt`, `FabFilter Pro-Q 3`, …), referenced sample paths, and whether each of those samples still exists on disk.

Logic Pro: title, artist and genre from the bundle's project information, the tempo map, and the audio files inside the bundle — which you can audition even when no render exists.

## Status

Version 1.6.1. Built and used daily on a Mac with a library of ~16,000 `.flp` files, so the macOS path is the well-trodden one.

Known limits, stated honestly:

- **Rendering needs FL Studio installed.** Indexing, searching, auditioning and cleanup do not.
- **The Windows FL Studio command line is untested.** The Windows build indexes and plays; rendering there should be considered experimental.
- **Logic projects are indexed and auditionable, but not rendered.** Logic has no scriptable render CLI; that is a platform limit, not a missing feature.

## Privacy

Everything happens on your machine. The server binds to `127.0.0.1` and has no telemetry. There is no account, no sync service and no upload path: a zip leaves your machine only when you send it yourself.

## License

All rights reserved. The source is public so the work can be reviewed and learned from; it is not licensed for redistribution or commercial use. For licensing, collaboration or anything else, open an issue.
