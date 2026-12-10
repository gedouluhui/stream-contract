# StreamContract

[![CI](https://github.com/gedouluhui/stream-contract/actions/workflows/ci.yml/badge.svg)](https://github.com/gedouluhui/stream-contract/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/tag/gedouluhui/stream-contract?label=release&sort=semver)](https://github.com/gedouluhui/stream-contract/releases)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://github.com/gedouluhui/stream-contract/blob/main/pyproject.toml)
[![License](https://img.shields.io/github/license/gedouluhui/stream-contract)](LICENSE)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/gedouluhui/stream-contract/badge)](https://securityscorecards.dev/viewer/?uri=github.com/gedouluhui/stream-contract)


![Recorded terminal session](docs/assets/demo.svg)

*The demo replays a reference stream and an intentionally broken one, then re-runs each as single-cut replays. `--summary` keeps the verdict and the first divergence; the full report records every chunk size it tried. Paths shortened; every other character is the recorded output. Raw transcript: [docs/assets/demo.txt](docs/assets/demo.txt).*

**A network chunk is not an SSE event. Test what your client assumes.**

Offline byte-boundary tests for streaming clients, with an **explicit expected result** and a replayable failing partition. No model calls, API keys, proxies or runtime dependencies.

```python
from streamcontract import audit, parse_sse, replay_chunks

wire = 'data: snow: 雪\r\n\r\n'.encode()
expected = [{"event": "message", "data": "snow: 雪", "id": ""}]
report = audit(wire, parse_sse, expected)
print(report["status"], report["exhaustive_single_cuts"])
# pass True
```

Replace `parse_sse` with your own adapter: a callable accepting an iterable of byte chunks and returning a finite JSON-compatible result. Supply an oracle from the specification or a hand-checked fixture, **not the client's own baseline output**. An always-empty client fails; being consistently wrong is not a pass.

## Install and run

### Install from GitHub Release

```sh
python -m pip install "https://github.com/gedouluhui/stream-contract/releases/download/v0.2.0/streamcontract-0.2.0-py3-none-any.whl"
```

Requires Python 3.10+ and has no runtime dependencies. This command installs the wheel attached to the v0.2.0 GitHub Release. No PyPI publication is claimed.

### Install from a source checkout (alternative)

```sh
git clone https://github.com/gedouluhui/stream-contract.git
cd stream-contract
python -m pip install .
```

Then run the offline demo and check a recorded stream:

```sh
python -m streamcontract demo --json demo-report.json
python -m streamcontract check response.sse --json check-report.json
```

The demo runs a correct collector and an intentionally broken per-chunk UTF-8 decoder against the same synthetic stream. It exits successfully only if the first passes and the negative control fails. The negative control is not presented as a bug in a real SDK.

`check` validates a recorded stream using the narrow Chat text profile; it does **not** test your application's client. Use the Python `audit` API for that.

Existing outputs are protected; use `--force` deliberately. `check` exits 0 for a completed supported profile, 1 for incomplete/invalid/unsupported data, and 2 for input/output or CLI errors.

## Reproduce a failure

```python
failure = report["first_failure"]
if failure is not None:
    chunks = replay_chunks(wire, failure["chunk_sizes"])
    # Feed chunks to the same client adapter.
```

The report includes the exact chunk sizes, expected result, actual result or exception class, number of tested cases and whether all **single cuts** were exercised. It stops at the first failure.

Whole-stream and one-byte chunks are tested first, followed by single cuts and deterministic irregular partitions within the case budget. This is **not** exhaustive testing of the exponentially many possible partitions. Empty chunks, timing, backpressure, reconnects and transport/socket cancellation are not modeled. Cancelling the audit task itself triggers deterministic local cleanup. A pass covers only the supplied fixture and tested partitions.

## Async adapters

Use `audit_async` inside an existing event loop; it never creates or closes the loop. The adapter receives an async iterable of byte chunks and may return a JSON-compatible result directly or an awaitable:

```python
from streamcontract import audit_async, parse_sse, replay_chunks

async def client(chunks):
    return parse_sse([chunk async for chunk in chunks])

report = await audit_async(wire, client, expected)
failure = report["first_failure"]
if failure is not None:
    chunks = replay_chunks(wire, failure["chunk_sizes"])
```

The report schema, partition order, case budget, typed expected-result normalization and failure format are identical to `audit`. The same failure can be replayed with `replay_chunks`; a broken async adapter should produce the same counterexample as its synchronous equivalent. Adapter and result-normalization exceptions are recorded by class name only, never by message or traceback.

After **each case**, StreamContract closes the supplied async chunk iterator, then calls the adapter callable's `aclose()` hook (preferred) or `close()` hook. Awaitable close hooks are awaited. Cleanup also runs when the adapter raises or the audit task is cancelled; repeated cancellation cannot interrupt an in-flight adapter close. Cleanup exceptions become named failing cases unless an earlier client/normalization failure already identifies the cause. Cancellation still propagates as `CancelledError` after cleanup. Resource-owning adapters must terminate; StreamContract does not add timeouts or sandbox trusted code.

Run the offline async example with `python scripts/example_async.py`. It checks exact sync/async parity for both a correct Chat collector and an intentionally broken per-chunk UTF-8 decoder, and verifies adapter close counts.

## What is supported?

- **SSE framing:** incremental UTF-8 replacement decoding, one initial BOM, CR/LF/CRLF, comments, multi-line data, empty data, persistent IDs and discarded incomplete trailing events, following [WHATWG event-stream interpretation](https://html.spec.whatwg.org/multipage/server-sent-events.html#event-stream-interpretation).
- **Chat text profile:** indexed text choices, role-only deltas, supported terminal reasons (`stop`, `length`, `content_filter`) and optional empty-choices usage chunks. Missing `[DONE]` or unfinished choices is incomplete. An empty reason is a profile error; unknown/future reasons are unsupported, never silently complete. Tool calls, refusals/other non-text deltas, named SSE events and Responses API streams are explicitly unsupported.
- **Independent oracle:** typed JSON comparison distinguishes `true` from `1` and rejects NaN/Infinity or non-JSON results. A local callable is trusted executable code, **not sandboxed**.

The text collector intentionally checks a small behavior contract, not every OpenAI schema field. It ignores unrelated top-level fields. Completion means the supported choices finished and the profile's end marker was observed, not that the connection was healthy or the model answer correct. SSE framing, vendor schema, model-output validity and transport failure are different questions.

Limits: parser 1 MiB total input and 65,536 characters per line/event by default; audit 65,536 input bytes and 512 cases by default (configurable 2..2,048). Result normalization is limited to 20,000 visited JSON nodes, depth 64 and 1 MiB of encoded JSON. Integers are limited to 4,096 magnitude bits **before** decimal encoding; incoming integer tokens also have a digit preflight. Nonfinite values, including overflow from `1e309`, are rejected during input parsing. Oversized expected results are rejected and oversized client results become named failing cases. Inputs and adapters must terminate. Reports may contain input/output text; use synthetic fixtures before sharing them.

## A real, offline SDK comparison

If the OpenAI Python SDK is already installed:

```sh
python scripts/check_openai_decoder.py
```

This uses the SDK's **internal** `SSEDecoder.iter_bytes` interface and prints the exact version. In the historical [openai-decoder-2.36.0.json](docs/openai-decoder-2.36.0.json) local check of **openai 2.36.0**, a Unicode/CRLF fixture passed; the same valid SSE stream with a leading UTF-8 BOM returned no event instead of the expected event. The latter failed even as one whole chunk: it is a **framing compatibility difference**, not a boundary-dependent failure, not a claim about the live OpenAI service, and not an assertion about later SDK versions. The script does not require that the difference persist; a fixed SDK can pass both fixtures.

No API request, OpenAI client initialization or credential lookup is performed by the comparison. The reference events are explicit literals; no success conclusion is borrowed from another decoder.

## Development

```sh
python -m pip install --upgrade build setuptools wheel
python scripts/verify.py
python scripts/example_async.py
python scripts/check_docs.py
python -m build --no-isolation
python scripts/check_sdist.py dist/streamcontract-0.2.0.tar.gz
```

Tests cover known SSE cases at every single cut, byte-at-a-time Unicode, incomplete endings, wrong types, budgets, multiple choices, unsupported tools, always-empty clients, replay, CLI exit codes and overwrite protection. Async coverage proves report parity, running-loop support, replayable broken controls, named exceptions, adapter/iterator cleanup and repeated-cancellation safety. Python 3.10+ syntax; local execution verified on Python 3.12.3. Optional SDK comparison is separate from the dependency-free suite. See [historical v0.1.3 validation evidence](docs/validation-v0.1.3.md).

For full provider API acceptance, use established tools such as [Open Responses acceptance tests](https://www.openresponses.org/compliance). For routing/translation use the appropriate gateway or SDK. StreamContract focuses on a small, explainable client fixture and counterexample, not replacing those projects.

Contributions: provide a minimal public/synthetic wire fixture, independent expected semantics, client/version and reproducible command. Add a failing test first. Do not include real API keys, private prompts or user logs. Be respectful and keep discussion grounded in evidence.

## 中文简介

离线测试流式客户端是否错误依赖字节分块边界，输出可重放的失败切分。必须提供独立期望值，不能用“各次都一样”自证正确；首版只处理 SSE 和有限的 Chat 文本协议，不调用模型、不执行工具调用。

`audit_async` 可在已有事件循环内 `await`，不会创建或关闭事件循环。适配器接收字节块的异步迭代器，可直接返回 JSON 结果或返回 awaitable；报告结构、分块方案、预算、类型化期望值归一化和失败格式均与 `audit` 完全相同。每个用例结束后先关闭异步块迭代器，再优先调用适配器的 `aclose()`（否则调用 `close()`）。适配器异常、结果归一化异常、取消审计任务及清理期间重复取消均有确定性处理；异常只记录类名，不记录消息或 traceback，取消在清理完成后继续传播。运行 `python scripts/example_async.py` 可验证同步/异步正确收集器与故意损坏的分块 UTF-8 解码器报告完全一致，并核对关闭次数。

## License

MIT. Original code developed with AI assistance, backed by explicit counterexamples and review. Linked specifications/SDKs are references; no third-party implementation is bundled. No adoption, performance or full-protocol compliance claim is made.

## Quickstart and support

### Problem
Test whether a streaming client incorrectly depends on network chunk boundaries by replaying explicit SSE expectations and failing partitions.

### Install
```sh
python -m pip install .
```

### Success
```sh
python -m streamcontract demo --json demo-report.json
```
Expected: The correct collector passes and the intentionally broken decoder is rejected; exit 0.

### Deliberate failure
```sh
python -m streamcontract check missing.sse --json check-report.json
```
Expected: The missing input is rejected with exit 2 and no success is claimed.

### Evidence and coverage boundaries
Evidence covers known SSE cases at every single cut, byte-at-a-time Unicode, incomplete endings, wrong types, budgets, multiple choices, replay, CLI exit codes, and an optional versioned SDK comparison. A pass covers only the supplied fixture and tested partitions, not all exponentially many partitions or live transport behavior.

### Support status
Version 0.2.0 supports Python 3.10+ and has no runtime dependencies. Local execution was verified on Python 3.12.3. Install from the GitHub Release wheel or use the documented source-checkout alternative; this README does not claim a PyPI release. Maintenance is best-effort with no SLA.

### Limitations
The audit is bounded to 65,536 input bytes and 512 cases by default. Timing, backpressure, reconnects, transport/socket cancellation, tool calls, refusals, named events, and Responses API streams are not modeled. Cancelling an audit task does clean up local adapters. Adapters are trusted executable code and must terminate.
