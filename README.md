# TokenScope

**Know your tokens before you read.**

TokenScope is a small, local-first token estimator for AI coding workflows. Its primary purpose is to let an MCP-connected LLM check the estimated token count of selected files **before** using its normal file-reading tools.

TokenScope counts files locally and returns token estimates and file metadata only. File contents are never returned by the MCP server.

## How it works

1. Start TokenScope's MCP server with an explicit project-directory allow-list.
2. Before reading files, the LLM calls \`check_before_read\` with the intended paths.
3. TokenScope counts the selected files using the configured tokenizer and returns per-file counts and their total.
4. The LLM decides what to read, then uses its normal file-reading tools.

The check is advisory. TokenScope does not intercept, block, or replace the LLM host's file-reading tools.

## Install

Python 3.11 or newer is required.

### Windows PowerShell

\`\`\`powershell
git clone https://github.com/stickleetoto/TokenScope.git
cd TokenScope

py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[mcp]"
\`\`\`

To launch the desktop application instead:

\`\`\`powershell
python -m pip install -e .
python -m tokenscope
\`\`\`

## Start the MCP server

Allow only the project directory that the LLM should inspect:

\`\`\`powershell
tokenscope mcp --root "E:\Projects\MyProject" --encoding o200k_base
\`\`\`

Supported encodings:

- \`o200k_base\`
- \`cl100k_base\`
- \`p50k_base\`

The default is \`o200k_base\`. Select an encoding appropriate to the target model when possible. These encodings are not universal tokenizers, so counts for a model using a different tokenizer are estimates.

### Claude Desktop configuration example

Use the absolute Python path from the virtual environment and the actual project path:

\`\`\`json
{
  "mcpServers": {
    "tokenscope": {
      "command": "E:\\E-project\\TokenScope\\.venv\\Scripts\\python.exe",
      "args": [
        "-m",
        "tokenscope",
        "mcp",
        "--root",
        "E:\\Projects\\MyProject",
        "--encoding",
        "o200k_base"
      ]
    }
  }
}
\`\`\`

For Claude Code, Codex, or another MCP host, register the same command as a local stdio MCP server using that host's MCP configuration. Restart the host after changing its configuration.

## MCP tools

TokenScope exposes two small tools.

### \`check_before_read\`

Check one or more intended files before the LLM reads them.

Example arguments:

\`\`\`json
{
  "paths": [
    "src/main.py",
    "README.md",
    "docs/design.md"
  ],
  "encoding": "o200k_base",
  "budget": 32000
}
\`\`\`

- \`paths\`: 1–100 file paths.
- \`encoding\`: optional; defaults to the server's configured encoding.
- \`budget\`: optional positive integer for a simple budget comparison.

The result contains each file's estimated token count, the total, skipped paths, and (when supplied) remaining or excess budget. Duplicate paths are counted once. File contents are never returned.

### \`list_allowed_roots\`

Lists the directories the server is permitted to inspect.

## Tell the agent to check first

Add a short instruction to the project-level \`AGENTS.md\`, \`CLAUDE.md\`, or the equivalent instructions file used by the MCP host:

\`\`\`text
Before reading project files, call TokenScope's check_before_read MCP tool
with the file paths you intend to read. Use its token estimates to understand
the context cost, then read the files normally with your usual tools.
Do not treat the estimate as the total cost of the full conversation.
\`\`\`

This instruction asks the agent to use the tool; it is not an enforcement mechanism. The host's native file-reading tools remain unchanged.

## Accuracy and limits

- Counts cover eligible file text only.
- System prompts, chat history, tool definitions, message framing, and provider-specific overhead are not included.
- The result is an estimate for the selected tokenizer, not a guarantee of the exact API input-token count or billed usage.
- Files larger than 2 MiB, binary files, common generated directories, dotenv files, and common credential files are skipped by the default scan policy.
- A scan never returns file contents through MCP.

## Local desktop and CLI

The desktop application remains available for manual folder analysis:

\`\`\`powershell
python -m tokenscope
\`\`\`

The CLI can inspect a file or directory locally:

\`\`\`powershell
tokenscope scan . --encoding o200k_base --budget 32000
tokenscope scan . --json
\`\`\`

## Development

\`\`\`powershell
python -m pip install -e ".[dev,mcp]"
python -m pytest -q
python -m compileall -q src/tokenscope
\`\`\`

## Project scope

TokenScope 1.0 is intentionally focused: estimate file token counts before an LLM reads them. It does not attempt automatic read interception, context-window optimization, agent orchestration, or model benchmarking.

## License

MIT
