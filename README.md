# TokenScope

**Know your tokens.** TokenScope is a local-first desktop utility for inspecting how many tokens your project files contain before you send them to an AI model or coding agent.

> v0.4.3 adds Claude request and message-boundary experiments to the local inspection tools. TokenScope scans local text files, counts them with an explicitly selected tokenizer, shows a per-file breakdown, and exports a JSON report.

## Features

- Scan a folder recursively without uploading file contents.
- Drop a single local folder onto the window to select it; scanning requires clicking Analyze project.
- Remember up to 10 successfully scanned folders, tokenizer choices, and the context budget locally using Qt settings.
- Show total tokens, text-file count, character count, and context-budget usage.
- Sort files by token count to find the largest context contributors.
- Filter scanned files by case-insensitive filename, relative path, or extension. The filtered table shows its own token subtotal; JSON export and project totals still cover the full scan.
- Change the context budget after scanning to instantly see remaining or excess tokens.
- Use OpenAI `o200k_base`, `cl100k_base`, or `p50k_base` encodings through `tiktoken`.
- Optionally load a local Hugging Face `tokenizer.json` file.
- Select multiple visible files (Ctrl/Shift or Select visible files) to see their combined tokens and budget usage. Changing filters clears the selection.
- Export the full scan to JSON or CSV (UTF-8 with BOM). CSV contains metadata only, and formula-like text is prefixed with an apostrophe for spreadsheet safety.
- Skip common generated folders, binary files, large files, and common secret/config files by default.

## Important accuracy note

Token counts are specific to the tokenizer selected in the UI. `o200k_base` and `cl100k_base` are encodings, not universal token counts for every AI model. A local Hugging Face `tokenizer.json` should match the target model to produce a model-relevant count.

TokenScope counts **file text only**. It does not include system prompts, chat-message wrappers, tool calls, hidden context, or provider-specific request formatting. The context-budget percentage is therefore a planning aid, not a prediction of the exact API request usage.

## Requirements

- Python 3.11 or newer
- Windows, macOS, or Linux

## Install and run

```bash
git clone https://github.com/stickleetoto/TokenScope.git
cd TokenScope
```

On Windows PowerShell, the helper script creates the virtual environment, installs dependencies, and launches the app:

```powershell
.\run.ps1
```

On macOS / Linux:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
python -m tokenscope
```

To enable local Hugging Face tokenizer files:

```bash
python -m pip install -e ".[huggingface]"
```

## CLI (no GUI launch)

After installing TokenScope, run:

```bash
tokenscope scan src/tokenscope/scanner.py
tokenscope scan . --encoding o200k_base --budget 128000
tokenscope scan . --json
tokenscope scan . --budget 32000 --fail-over-budget
tokenscope scan . --tokenizer-json /path/to/tokenizer.json --json
```

`python -m tokenscope scan ...` is equivalent. Without arguments, the original
GUI opens. Use `tokenscope --help` for usage. JSON reports go to stdout; no
file contents are included. Redirect stdout to a file to save a report.
Exit codes: 0 = successful scan, 1 = inspection error or skipped explicit file,
2 = invalid arguments, 3 = exceeded the budget with `--fail-over-budget`.
The CLI shares the normal file exclusions and 2 MiB file limit. Directory
scans omit prefiltered paths from skipped counts; inspect the scope and warnings
before interpreting totals as a complete project count. File contents stay
local; tiktoken may download its vocabulary on first use.
The CLI itself does not import PySide6, although the default package installation
still includes the GUI dependency.

## Claude API token-count test

Install the optional Anthropic Python SDK:

```powershell
python -m pip install -e ".[claude]"
```

Set your API key in the current PowerShell session (do not commit it or paste it
into chat):

```powershell
$env:ANTHROPIC_API_KEY = "your-Anthropic-API-key"
```

Count one reviewed, non-sensitive text file:

```powershell
tokenscope claude-count .\src\tokenscope\scanner.py --model claude-opus-5-5 --send-to-anthropic
```

Add `--system "You are a code reviewer."` to include a system prompt in the
Claude-side count, or `--json` for machine-readable output. The command requires
`--send-to-anthropic` as an explicit confirmation because the selected file's
text is transmitted to Anthropic. It uses `ANTHROPIC_API_KEY` from the environment
and never accepts the key as a command-line argument.

This calls Anthropic's `POST /v1/messages/count_tokens` endpoint. It counts the
input but does not generate a Claude response. Anthropic documents token counting
as free of charge, subject to rate limits. The Claude result includes message
structure and any supplied system prompt; the local `tiktoken` baseline counts
raw file text only, so their difference is a practical comparison, not a pure
vocabulary-only comparison. The benchmark command uses six built-in synthetic samples (Korean prose, English prose, Python, JSON, Markdown, and mixed Unicode) and sends no local project files.

**Privacy:** do not run this command on secrets, credentials, private keys,
personal data, or code you are not allowed to send to Anthropic. TokenScope's
normal exclusions and 2 MiB file limit still apply.


Run a repeatable benchmark using TokenScope's built-in synthetic samples:

```powershell
tokenscope claude-benchmark --send-to-anthropic --json
```

Compare two model IDs in one run (six API count requests per model):

```powershell
tokenscope claude-benchmark --model claude-opus-5-5 --model claude-sonnet-4-6 --send-to-anthropic
```

The benchmark covers Korean prose, English prose, Python source, JSON, Markdown,
and mixed Unicode. It reuses one API client, reports per-sample and per-model
aggregates, and never reads local files. The --send-to-anthropic flag is still
required because the built-in sample text is transmitted to Anthropic. Token
counting does not generate a response. Each sample is a separate count request,
so the request count is six per model.

## Claude message-boundary benchmark

Run the same six built-in synthetic samples through several request layouts:

```powershell
tokenscope claude-boundary-benchmark --send-to-anthropic --json
```

Compare models (nine count-token requests per model):

```powershell
tokenscope claude-boundary-benchmark --model claude-opus-5-5 --model claude-opus-4-8 --send-to-anthropic
```

The experiment compares:
1. Six separate API requests, each containing one user message.
2. One request containing six consecutive user messages. Anthropic documents
   that consecutive same-role messages are combined into one turn.
3. A diagnostic one-request control with six alternating user/assistant turns.
4. One request containing a single user message with all samples concatenated.

All four strategies carry the same text payload and explicit sample separators.
The alternating-role control helps distinguish same-role coalescing from
turn-boundary effects. The local baseline is reported both as the sum of
per-segment token counts and as the token count of the concatenated message.
No local files are read, no system prompt is added, and no model response is
generated. The explicit `--send-to-anthropic` flag is required.

## MCP server

Install the optional official MCP Python SDK v2 dependency:

```bash
python -m pip install -e ".[mcp]"
```

Start a stdio server and explicitly allow one or more project directories:

```bash
tokenscope mcp --root /absolute/path/to/project
tokenscope mcp --root /path/to/project-a --root /path/to/project-b --encoding o200k_base
```

The server exposes four read-only tools:

- `list_allowed_roots`: show the directories this server may inspect.
- `estimate_file_tokens`: count one file before an agent decides to read it.
- `estimate_project_tokens`: return project totals and the largest files.
- `compare_tokenizers`: compare two or three supported OpenAI encodings and return up to 25 largest files by default (`top_files` can be set from 1 to 100).

Relative paths are accepted when exactly one root is configured. With multiple
roots, use absolute paths. Paths resolving outside the allow-list are rejected.
Symbolic-link paths are rejected. Existing scan exclusions and the 2 MiB per-file
limit still apply. MCP tools return counts and file metadata only; they never
return file contents or provide file-write, shell, or delete operations. Do not
expose untrusted directories as allowed roots.

### Claude Desktop example

Use the absolute Python executable from the environment where TokenScope and
the `mcp` extra are installed:

```json
{
  "mcpServers": {
    "tokenscope": {
      "command": "/absolute/path/to/venv/bin/python",
      "args": [
        "-m", "tokenscope", "mcp",
        "--root", "/absolute/path/to/project"
      ]
    }
  }
}
```

On Windows, set `command` to the venv's `Scripts\\python.exe` and use
Windows absolute paths. Restart the MCP host after changing its configuration.
The stdio transport is reserved for MCP protocol messages; do not print
application logs to stdout.

## Compare tokenizers (CLI)

```bash
tokenscope compare .
tokenscope compare main.py --encoding o200k_base --encoding cl100k_base
tokenscope compare . --encoding o200k_base --tokenizer-json /path/to/tokenizer.json --json
tokenscope compare . --no-cache
```

With no explicit profiles, compare uses the three built-in OpenAI encodings.
Select at least two distinct profiles using repeatable encoding or local JSON options.
Every eligible file is read once and the same decoded text is counted by each
profile. JSON includes per-file counts and per-profile totals and cache statistics;
text output shows totals. Each tokenizer has its own SQLite identity, shared with
normal scans. These are tokenizer counts, not exact model API request costs.
Local Hugging Face profiles require the matching tokenizer JSON and optional
`tokenizers` dependency. No Claude-specific count is claimed.

## Incremental token counting (SQLite)

The GUI and CLI automatically reuse cached token counts when the file bytes and
selected tokenizer identity match. Every scan still reads and hashes eligible
files (SHA-256), so same-size edits and preserved timestamps are detected.
Deleted files are never included in new scan totals. The database stores hashes,
tokenizer identities and token counts, not file contents or project paths.
It retains up to 100,000 distinct entries, evicting oldest inserted entries.

- Windows: `%LOCALAPPDATA%/TokenScope/counts-v1.sqlite3`
- Linux: `${XDG_CACHE_HOME:-~/.cache}/TokenScope/counts-v1.sqlite3`
- macOS: `~/Library/Caches/TokenScope/counts-v1.sqlite3`

Use `tokenscope scan . --no-cache` to bypass reads and writes. JSON reports
include cache hits, computed file counts and any cache error. Cache failure falls
back to normal counting; unrecognized tokenizer identities are not cached.
Delete the database with all TokenScope processes closed to clear it. SQLite
is included with Python; no additional dependencies are required.

## Development

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
```

## Default scan exclusions

TokenScope skips common generated directories such as `.git`, `.venv`, `node_modules`, `__pycache__`, `dist`, and `build`. It also skips dotenv files, common credential files, binary formats, and files larger than 2 MiB by default. This keeps scans faster and reduces the chance of inspecting secrets accidentally.

These are defaults for v0.1; configurable include/exclude rules are planned.

## Roadmap

### v0.1 — Local inspection

- [x] Recursive folder scan
- [x] Per-file token and character counts
- [x] OpenAI tokenizer encodings
- [x] Local Hugging Face tokenizer support
- [x] Context-budget indicator
- [x] JSON and CSV export
- [x] Selected-file token totals
- [x] Basic tests
- [x] Live file-path and extension filtering
- [x] Live context-budget updates
- [x] Recent folders and saved preferences
- [x] Folder drag and drop
- [x] Headless CLI for file/folder inspection

### Next

- [x] Incremental scan cache (SQLite)
- [ ] Include/exclude rules in the UI
- [ ] File preview and selected-file analysis
- [x] Compare multiple tokenizer profiles in one scan
- [x] MCP server: estimate tokens before an agent reads a file
- [x] Claude API token-count smoke test
- [ ] Agent-specific context budget presets

## License

MIT
