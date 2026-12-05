"""Deterministic partition audits against an explicit, independent JSON oracle."""
import asyncio
import inspect
import json
import math
from collections.abc import Callable, Iterable

from .numbers import check_integer


def _canonical(value):
    visited = 0
    def check(x, depth=0):
        nonlocal visited
        visited += 1
        if visited > 20000 or depth > 64:
            raise ValueError('result exceeds node or nesting budget')
        if type(x) is str:
            if len(x) > 1048576:
                raise ValueError('result string exceeds 1 MiB character budget')
            return
        if x is None or type(x) is bool:
            return
        if type(x) is int:
            check_integer(x)
            return
        if type(x) is float and math.isfinite(x):
            return
        if type(x) is list:
            for child in x:
                check(child, depth + 1)
            return
        if type(x) is dict:
            for key, child in x.items():
                if type(key) is not str:
                    raise ValueError('result object keys must be strings')
                check(key, depth + 1)
                check(child, depth + 1)
            return
        raise ValueError('expected/client result must be finite JSON with string object keys')
    check(value)
    encoder = json.JSONEncoder(ensure_ascii=True, sort_keys=True, allow_nan=False, separators=(',', ':'))
    parts, size = [], 0
    for part in encoder.iterencode(value):
        size += len(part)  # ensure_ascii means characters and UTF-8 bytes agree.
        if size > 1048576:
            raise ValueError('normalized result exceeds 1 MiB')
        parts.append(part)
    return ''.join(parts)


def replay_chunks(data: bytes, sizes: Iterable[int]) -> list[bytes]:
    if type(data) is not bytes:
        raise ValueError('data must be bytes')
    sizes = list(sizes)
    if any(type(n) is not int or n <= 0 for n in sizes) or sum(sizes) != len(data):
        raise ValueError('chunk sizes must be positive integers covering the input exactly')
    chunks, start = [], 0
    for n in sizes:
        chunks.append(data[start:start+n])
        start += n
    return chunks


def _plans(n):
    if not n:
        yield ()
        return
    yield (n,)
    yield (1,) * n
    for cut in range(1, n):
        yield (cut, n-cut)
    for widths in ((2, 3, 5), (7, 1, 11), (13, 17)):
        sizes, remaining, i = [], n, 0
        while remaining:
            take = min(widths[i % len(widths)], remaining)
            sizes.append(take)
            remaining -= take
            i += 1
        yield tuple(sizes)


def _prepare(data, client, expected, max_cases):
    if type(data) is not bytes or len(data) > 65536:
        raise ValueError('audit needs bytes of length at most 65536')
    if not callable(client):
        raise TypeError('client must be callable')
    if type(max_cases) is not int or not 2 <= max_cases <= 2048:
        raise ValueError('max_cases must be an integer in 2..2048')
    return _canonical(expected)


def _new_report(length, max_cases):
    return {'status': 'pass', 'checked': 0, 'available_single_cuts': max(0, length-1),
            'exhaustive_single_cuts': False, 'max_cases': max_cases, 'first_failure': None}


def _failure(plan, want):
    return {'chunk_sizes': list(plan), 'expected': json.loads(want)}


def audit(data: bytes, client: Callable, expected, *, max_cases: int = 512) -> dict:
    """Audit finite partitions, not all possible partitions or a whole vendor API.

    The local client is trusted executable code, NOT sandboxed. The caller must
    supply an independent expected result; it is never inferred from the client.
    """
    want = _prepare(data, client, expected, max_cases)
    report = _new_report(len(data), max_cases)
    seen, cuts = set(), set()
    for plan in _plans(len(data)):
        if plan in seen:
            continue
        if report['checked'] >= max_cases:
            break
        seen.add(plan)
        report['checked'] += 1
        if len(plan) == 2:
            cuts.add(plan[0])
        failure = _failure(plan, want)
        try:
            actual = _canonical(client(iter(replay_chunks(data, plan))))
        except Exception as exc:
            failure['exception'] = type(exc).__name__
        else:
            if actual == want:
                continue
            failure['actual'] = json.loads(actual)
        report['status'] = 'fail'
        report['first_failure'] = failure
        break
    report['exhaustive_single_cuts'] = len(cuts) == report['available_single_cuts']
    return report


class _AsyncChunks:
    """Replayable async chunk iterator, closable even before its first read."""
    def __init__(self, chunks):
        self._chunks = iter(chunks)
        self.closed = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.closed:
            raise StopAsyncIteration
        try:
            return next(self._chunks)
        except StopIteration:
            raise StopAsyncIteration from None

    async def aclose(self):
        self.closed = True


async def _close_adapter(client):
    closer = getattr(client, 'aclose', None)
    if closer is None:
        closer = getattr(client, 'close', None)
    if closer is not None:
        result = closer()
        if inspect.isawaitable(result):
            await result


async def _finish_cleanup(awaitable):
    """Finish cleanup despite repeated cancellation, then preserve cancellation."""
    task = asyncio.ensure_future(awaitable)
    cancelled = False
    while True:
        try:
            result = await asyncio.shield(task)
        except asyncio.CancelledError:
            if task.done():
                raise
            cancelled = True
        except BaseException:
            if cancelled:
                raise asyncio.CancelledError from None
            raise
        else:
            if cancelled:
                raise asyncio.CancelledError
            return result


async def audit_async(data: bytes, client: Callable, expected, *, max_cases: int = 512) -> dict:
    """Async equivalent of :func:`audit`, safe to await in an existing event loop.

    ``client`` receives an async iterable of byte chunks and may return a JSON
    result directly or an awaitable. After every case its chunk iterator is
    closed, then the callable's ``aclose`` (preferred) or ``close`` hook. These
    hooks run on success, failure and cancellation; cleanup exceptions become
    named failing cases unless an earlier failure already identifies the cause.
    Adapters are trusted executable code, NOT sandboxed.
    """
    want = _prepare(data, client, expected, max_cases)
    report = _new_report(len(data), max_cases)
    seen, cuts = set(), set()
    for plan in _plans(len(data)):
        if plan in seen:
            continue
        if report['checked'] >= max_cases:
            break
        seen.add(plan)
        report['checked'] += 1
        if len(plan) == 2:
            cuts.add(plan[0])
        failure = _failure(plan, want)
        chunks = _AsyncChunks(replay_chunks(data, plan))
        cleanup_error = None
        matched = False
        try:
            try:
                result = client(chunks)
                if inspect.isawaitable(result):
                    result = await result
                actual = _canonical(result)
            except Exception as exc:
                failure['exception'] = type(exc).__name__
            else:
                if actual == want:
                    matched = True
                else:
                    failure['actual'] = json.loads(actual)
        finally:
            try:
                await chunks.aclose()
            except Exception as exc:
                cleanup_error = exc
            try:
                await _finish_cleanup(_close_adapter(client))
            except Exception as exc:
                if cleanup_error is None:
                    cleanup_error = exc
        if matched and cleanup_error is None:
            continue
        if cleanup_error is not None and 'exception' not in failure and 'actual' not in failure:
            failure['exception'] = type(cleanup_error).__name__
        report['status'] = 'fail'
        report['first_failure'] = failure
        break
    report['exhaustive_single_cuts'] = len(cuts) == report['available_single_cuts']
    return report
