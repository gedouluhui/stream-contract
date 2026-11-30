"""Run a sync/async parity audit and a deliberately broken async control."""
import asyncio
import json

from streamcontract import audit, audit_async, collect_chat
from streamcontract.demo import demo_wire


EXPECTED = {
    'status': 'complete',
    'choices': [{'index': 0, 'text': 'Hello 雪', 'finish_reason': 'stop'}],
    'usage': {'total_tokens': 5},
    'diagnostic': None,
}


class AsyncChatAdapter:
    """Minimal resource-owning adapter demonstrating deterministic cleanup."""
    def __init__(self):
        self.close_calls = 0

    async def __call__(self, chunks):
        return collect_chat([chunk async for chunk in chunks])

    async def aclose(self):
        self.close_calls += 1


async def broken_control(chunks):
    parts = []
    async for chunk in chunks:
        # Intentionally wrong: decoding each network chunk independently corrupts Unicode.
        parts.append(chunk.decode('utf-8', errors='replace'))
    return collect_chat([''.join(parts).encode('utf-8')])


async def main():
    wire = demo_wire()
    adapter = AsyncChatAdapter()
    # This is already a running loop: audit_async never calls asyncio.run().
    reference, broken = await asyncio.gather(
        audit_async(wire, adapter, EXPECTED),
        audit_async(wire, broken_control, EXPECTED),
    )
    sync_reference = audit(wire, collect_chat, EXPECTED)

    def broken_sync(chunks):
        text = ''.join(chunk.decode('utf-8', errors='replace') for chunk in chunks)
        return collect_chat([text.encode('utf-8')])
    sync_broken = audit(wire, broken_sync, EXPECTED)
    parity = reference == sync_reference and broken == sync_broken
    report = {
        'schema': 'streamcontract.async-example.v1',
        'sync_async_parity': parity,
        'reference': reference,
        'broken_control': broken,
        'adapter_close_calls': adapter.close_calls,
        'note': 'Synthetic fixture; the per-chunk decoder is intentionally broken, not an SDK bug.',
    }
    print(json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False))
    return 0 if parity and reference['status'] == 'pass' and broken['status'] == 'fail' else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
