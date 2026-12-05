"""Async boundary audits must preserve the synchronous JSON contract."""
import asyncio
import contextlib
import json
import unittest

try:
    from streamcontract import audit, audit_async, parse_sse, replay_chunks
except ModuleNotFoundError:
    audit = audit_async = parse_sse = replay_chunks = None


async def collect_async(chunks):
    return parse_sse([chunk async for chunk in chunks])


class AsyncChunks:
    """An async chunk stream with observable, deterministic finalization."""
    def __init__(self, chunks):
        self._chunks = iter(chunks)
        self.closed = False
        self.yielded = []

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.closed:
            raise StopAsyncIteration
        try:
            chunk = next(self._chunks)
        except StopIteration:
            raise StopAsyncIteration from None
        self.yielded.append(chunk)
        return chunk

    async def aclose(self):
        self.closed = True


class Adapter:
    def __init__(self, events=None, error=None, cleanup_error=None):
        self.events = events if events is not None else []
        self.error = error
        self.cleanup_error = cleanup_error
        self.chunks = []
        self.close_calls = 0

    async def __call__(self, chunks):
        self.chunks.append(chunks)
        try:
            async for chunk in chunks:
                self.events.append(('yield', chunk))
                if self.error is not None:
                    raise self.error
        finally:
            self.events.append(('consumed',))
        return []

    async def aclose(self):
        self.close_calls += 1
        self.events.append(('close',))
        if self.cleanup_error is not None:
            raise self.cleanup_error


class AuditAsyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.assertIsNotNone(audit_async, 'async boundary audit is not implemented')
        self.data = b'data: ok\n\n'
        self.expected = [{'event': 'message', 'data': 'ok', 'id': ''}]

    async def test_sync_async_reports_are_identical_for_reference_and_broken_controls(self):
        def broken_sync(chunks):
            return [event for chunk in chunks for event in parse_sse([chunk])]

        async def broken_async(chunks):
            return [event async for chunk in chunks for event in parse_sse([chunk])]

        for data, expected in [(self.data, self.expected), (b'', []),
                               ('data: snow: 雪\r\n\r\n'.encode(),
                                [{'event': 'message', 'data': 'snow: 雪', 'id': ''}])]:
            for budget in (2, 512):
                with self.subTest(data=data, budget=budget):
                    sync = audit(data, parse_sse, expected, max_cases=budget)
                    asynchronous = await audit_async(data, collect_async, expected, max_cases=budget)
                    self.assertEqual(asynchronous, sync)
                    self.assertEqual(asynchronous['status'], 'pass')
                    broken_sync_report = audit(data, broken_sync, expected, max_cases=budget)
                    broken_async_report = await audit_async(data, broken_async, expected, max_cases=budget)
                    self.assertEqual(broken_async_report, broken_sync_report)
                    self.assertEqual(broken_async_report['status'], 'fail' if data else 'pass')

    async def test_failure_is_replayable_with_identical_chunk_sizes(self):
        async def broken(chunks):
            return [event async for chunk in chunks for event in parse_sse([chunk])]

        report = await audit_async(self.data, broken, self.expected)
        failure = report['first_failure']
        self.assertEqual(failure['expected'], self.expected)
        replayed = await broken(AsyncChunks(replay_chunks(self.data, failure['chunk_sizes'])))
        self.assertEqual(replayed, failure['actual'])
        json.dumps(report, allow_nan=False)

    async def test_typed_normalization_and_expected_validation_match_sync(self):
        for actual, expected, status in [(True, 1, 'fail'), (1, True, 'fail'),
                                         (float('nan'), None, 'fail'), ('x' * 1048577, None, 'fail')]:
            with self.subTest(status=status, expected=expected):
                async def client(_chunks, value=actual):
                    return value
                report = await audit_async(b'x', client, expected)
                self.assertEqual(report['status'], status)
                self.assertEqual(report['checked'], 1)
        async def client(_chunks):
            return 0
        with self.assertRaises(ValueError):
            await audit_async(b'x', client, float('nan'))

    async def test_invalid_arguments_fail_before_invoking_adapter(self):
        adapter = Adapter()
        cases = [(b'x' * 65537, 512), (b'x', 1), (b'x', True), (b'x', 2049)]
        for data, budget in cases:
            with self.subTest(size=len(data), budget=budget):
                with self.assertRaises(ValueError):
                    await audit_async(data, adapter, [], max_cases=budget)
        with self.assertRaises(ValueError):
            await audit_async('x', adapter, [])
        with self.assertRaises(TypeError):
            await audit_async(b'x', None, [])
        self.assertEqual(adapter.chunks, [])
        self.assertEqual(adapter.close_calls, 0)

    async def test_client_and_cleanup_exceptions_are_named_without_messages(self):
        for error, cleanup_error, name in [
                (RuntimeError('private client'), None, 'RuntimeError'),
                (None, RuntimeError('private cleanup'), 'RuntimeError'),
                (ValueError('private value'), None, 'ValueError')]:
            with self.subTest(name=name):
                adapter = Adapter(error=error, cleanup_error=cleanup_error)
                report = await audit_async(b'x', adapter, [])
                self.assertEqual(report['status'], 'fail')
                self.assertEqual(report['first_failure']['exception'], name)
                self.assertNotIn('private', str(report))
                self.assertEqual(adapter.close_calls, 1)

    async def test_adapter_and_each_chunk_iterator_are_closed_on_success_and_failure(self):
        for error in (None, RuntimeError('private')):
            with self.subTest(error=error):
                adapter = Adapter(error=error)
                received = []

                async def stream(chunks, _adapter=adapter):
                    try:
                        async for chunk in chunks:
                            yield chunk
                    finally:
                        _adapter.events.append(('stream-close',))

                async def client(chunks, _received=received, _error=error):
                    _received.append(chunks)
                    values = []
                    async with contextlib.aclosing(stream(chunks)) as events:
                        async for chunk in events:
                            values.append(chunk)
                            if _error is not None:
                                raise _error
                    return parse_sse(values)

                client.aclose = adapter.aclose
                report = await audit_async(self.data, client, self.expected)
                self.assertEqual(report['status'], 'fail' if error else 'pass')
                self.assertEqual(adapter.close_calls, report['checked'])
                self.assertEqual(len([event for event in adapter.events if event == ('stream-close',)]),
                                 report['checked'])
                for index in range(0, len(adapter.events), 2):
                    self.assertEqual(adapter.events[index:index+2],
                                     [('stream-close',), ('close',)])
                self.assertTrue(all(chunk.closed for chunk in received))

    async def test_prefers_async_close_and_never_calls_sync_close(self):
        class Both(Adapter):
            def close(self):
                raise AssertionError('sync close must not run when aclose exists')
        adapter = Both()
        report = await audit_async(b'x', adapter, [])
        self.assertEqual(report['status'], 'pass')
        self.assertEqual(adapter.close_calls, 1)

    async def test_runs_inside_existing_loop_and_awaits_sync_callable_result(self):
        loop = asyncio.get_running_loop()
        seen = []
        def client(chunks):
            async def consume():
                seen.append(loop)
                return b''.join([chunk async for chunk in chunks]).decode('ascii')
            return consume()
        report = await audit_async(self.data, client, self.data.decode('ascii'))
        self.assertEqual(report['status'], 'pass')
        self.assertEqual(set(seen), {loop})
        self.assertEqual(len(seen), report['checked'])

    async def test_cancelling_audit_closes_adapter_and_chunk_iterator(self):
        started = asyncio.Event()
        adapter = Adapter()
        async def blocked(chunks):
            self.chunks = chunks
            started.set()
            await asyncio.Event().wait()
        blocked.aclose = adapter.aclose
        task = asyncio.create_task(audit_async(self.data, blocked, []))
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(self.chunks.closed)
        self.assertEqual(adapter.close_calls, 1)

    async def test_sync_close_hook_is_supported_and_awaited_if_needed(self):
        class SyncCloser:
            def __init__(self):
                self.calls = 0
            async def __call__(self, _chunks):
                return []
            def close(self):
                self.calls += 1
        adapter = SyncCloser()
        report = await audit_async(b'x', adapter, [])
        self.assertEqual(report['status'], 'pass')
        self.assertEqual(adapter.calls, 1)

    async def test_sync_aclose_hook_is_supported(self):
        class SyncACloser:
            def __init__(self):
                self.calls = 0
            async def __call__(self, _chunks):
                return []
            def aclose(self):
                self.calls += 1
        adapter = SyncACloser()
        report = await audit_async(b'x', adapter, [])
        self.assertEqual(report['status'], 'pass')
        self.assertEqual(adapter.calls, 1)

    async def test_awaitable_close_hook_is_awaited(self):
        closed = []
        class AwaitableCloser:
            async def __call__(self, _chunks):
                return []
            def close(self):
                async def finish():
                    await asyncio.sleep(0)
                    closed.append(True)
                return finish()
        adapter = AwaitableCloser()
        report = await audit_async(b'x', adapter, [])
        self.assertEqual(report['status'], 'pass')
        self.assertEqual(closed, [True])

    async def test_repeated_cancellation_cannot_interrupt_adapter_cleanup(self):
        started = asyncio.Event()
        closing = asyncio.Event()
        release = asyncio.Event()
        closed = []

        async def client(_chunks):
            started.set()
            await asyncio.Event().wait()

        async def close_adapter():
            closing.set()
            await release.wait()
            closed.append(True)

        client.aclose = close_adapter
        task = asyncio.create_task(audit_async(b'x', client, []))
        await started.wait()
        task.cancel()
        await closing.wait()
        task.cancel()
        release.set()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(closed, [True])

    async def test_empty_stream_and_max_cases_keep_sync_report_shape(self):
        report = await audit_async(b'', collect_async, [])
        self.assertEqual(report, audit(b'', parse_sse, []))
        self.assertEqual(report['checked'], 1)
        self.assertTrue(report['exhaustive_single_cuts'])
        report = await audit_async(self.data, collect_async, self.expected, max_cases=2)
        self.assertEqual(report, audit(self.data, parse_sse, self.expected, max_cases=2))
        self.assertEqual(report['checked'], 2)
        self.assertFalse(report['exhaustive_single_cuts'])


if __name__ == '__main__':
    unittest.main()
