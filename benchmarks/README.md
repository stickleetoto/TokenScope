# Pre-read token measurements

Run `python benchmarks/pre_read.py` from a checkout after installing `.[mcp]`.
The benchmark uses the in-memory MCP client with the file cache disabled. It reads
ten Python files from the checkout containing the script. For the historical
comparison below use the v1.1 tree (bb40c582). The CLI source changed in v1.2.
To compare releases, run the same script against each installed version in
separate environments. The script prints the imported package version.

## v1.2 line fitting

Run `python benchmarks/fit_ranges.py` from a checkout with TokenScope installed.
The first run may download tokenizer vocabularies. Use LF checkout line endings
to reproduce these numbers. The experiment uses six source files, three start
positions (first, middle and fifth from last), six budgets (64, 128, 256, 500,
1,000 and 2,000), and three encodings. Each proposed interval is sliced again
with Python's text stream and measured with tiktoken's `encode_ordinary`.
Both code paths use the same vocabulary. The fixed baseline reads up to 40
physical lines from the same start, clipped at EOF, regardless of budget.

| Encoding | Cases | Fixed 40 over budget | Fit over budget | No fit | Pages at 500 |
| --- | ---: | ---: | ---: | ---: | ---: |
| o200k_base | 108 | 33 | 0 | 0 | 24 |
| cl100k_base | 108 | 33 | 0 | 0 | 23 |
| p50k_base | 108 | 39 | 0 | 0 | 31 |

The separate 500-token pagination check recovered the decoded text of all six
files for every encoding, with 78 pages in total. This corpus has no first
line too large for its budget. See the no-fit and mixed-newline unit tests.

The v1.2 MCP tool catalog measured 294 tokens, up from 284 in v1.1. With
`o200k_base`, `fit-500` used 24 argument tokens and a 116-token reply for
`scanner.py`. The returned 495-token prefix and the 140-token check together
exceed 500. Reserve separate space for the exchange and host overhead.
The 324 cases measure budget compliance. Actual agent task success and total
billable usage remain unmeasured.

## v1.0 versus v1.1 observations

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

## Next experiment

[Paired agent tasks and usage measurement](NEXT.md) describes a proposed v1.3 pilot.
