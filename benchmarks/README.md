# Pre-read token measurements

Run `python benchmarks/pre_read.py` from a checkout after installing `.[mcp]`.
The benchmark uses the in-memory MCP client with the file cache disabled. It reads
ten fixed Python files that are identical in v1.0.0 (bf108eb4) and this change.
To compare releases, run the same script against each installed version in
separate environments. The script prints the imported package version.

## Observations

Python 3.12, MCP 2.4.0, tiktoken 0.14.0, `o200k_base`. Both versions returned
the same full response counts. Compact mode kept every file's token estimate.

| Files | File text | Full reply | Compact reply | Reply reduction | Full args | Compact args |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1,894 | 177 | 92 | 48.0% | 17 | 21 |
| 5 | 6,012 | 332 | 147 | 55.7% | 47 | 51 |
| 10 | 13,295 | 522 | 214 | 59.0% | 86 | 90 |

The serialized `tools/list` result grew from 190 to 284 tokens. Charging that
catalog once plus arguments and one text reply, a single one-file call costs
13 more tokens (384 to 397). A single ten-file call costs 210 fewer (798 to 588).
Repeated calls can spread that catalog cost across a session.

Run `python benchmarks/pre_read.py --calls 2` to model two identical checks
per catalog load. The last column, `session_overhead`, is the catalog plus
the specified number of argument and reply pairs. Each row models an independent
session. File text is excluded. The script measures each exchange once and
projects repeat costs, so this calculation assumes no changes in message size.
For two single-file calls the v1.0 full and v1.1 compact totals are 578 and
510 tokens respectively, reversing the single-call result.

Two examples illustrate how the host's reading decision affects the total.

- Asking for lines 1–40 of `scanner.py` estimates 275 tokens versus 1,894 for the
  whole file. The range request and response add 36 and 97 tokens. A host that
  already knows the range could just read it and avoid the 133-token check.
- With 4,000 file tokens available, the priority plan selects 3,769 out of 13,295.
  The request and reply add 94 and 249 tokens outside that budget. Deferred files
  may be needed later. This example does not measure task completion.

Counts use compact JSON for arguments, the MCP text reply once, and SDK JSON
for the tool catalog. They exclude duplicate structured content, host framing,
server instructions, other tools, history and model output. Hosts may use a
different representation. These are component counts, not API usage or billing.
