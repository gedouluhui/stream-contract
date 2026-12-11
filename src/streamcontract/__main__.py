"""Offline CLI. Custom client adapters belong in trusted Python code, not JSON."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from .chat import collect_chat
from .demo import demo_report

_EXAMPLES = """examples:
  streamcontract demo --summary
  streamcontract check recorded.sse --summary
"""


def _write(path, text, overwrite):
    path = Path(path)
    if path.exists() and not overwrite:
        raise FileExistsError('output exists; use --force to replace it')
    fd, tmp = tempfile.mkstemp(prefix='.streamcontract-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if overwrite:
            os.replace(tmp, path)
        else:
            os.link(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _summarize(report):
    """Two lines a human can act on, instead of the full evidence tree.

    The JSON report is the product; it is also several hundred lines because it records
    every chunk size it tried. This view keeps the verdict and the first divergence.
    """
    reference = report['reference']
    broken = report['broken_control']
    lines = [
        'reference: {status}, {checked} cases, {cuts} single cuts, {mode}'.format(
            status=reference['status'], checked=reference['checked'],
            cuts=reference['available_single_cuts'],
            mode='exhaustive' if reference['exhaustive_single_cuts'] else 'partial'),
    ]
    failure = broken.get('first_failure') or {}
    detail = ''
    expected = (failure.get('expected') or {}).get('choices') or []
    actual = (failure.get('actual') or {}).get('choices') or []
    if expected and actual:
        left = expected[0].get('text')
        right = actual[0].get('text')
        detail = f'; text {left!r} became {right!r}'
    lines.append('broken:    {status} after {checked} cases{cuts}{detail}'.format(
        status=broken['status'], checked=broken['checked'],
        cuts='' if broken['exhaustive_single_cuts'] else ', cuts not exhausted',
        detail=detail))
    text = '\n'.join(lines) + '\n'
    # The CLI keeps stdout ASCII-safe on terminals that are not UTF-8.
    return text.encode('ascii', 'backslashreplace').decode('ascii')


def main(argv=None):
    p = argparse.ArgumentParser(
        prog='streamcontract',
        description='Offline SSE and LLM text-client boundary checks. No network calls.',
        epilog=_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='command', required=True)
    demo = sub.add_parser('demo', help='run a synthetic reference and intentionally broken control')
    check = sub.add_parser('check', help='check recorded SSE with the narrow Chat text profile')
    check.add_argument('input')
    for item in (demo, check):
        item.add_argument('--json', dest='output')
        item.add_argument('--force', action='store_true')
        item.add_argument('--summary', action='store_true',
                          help='print a two-line verdict instead of the full report')
    args = p.parse_args(argv)
    try:
        if args.output and Path(args.output).exists() and not args.force:
            raise FileExistsError('output exists; use --force to replace it')
        if args.command == 'check':
            if args.output and Path(args.input).resolve() == Path(args.output).resolve():
                raise ValueError('input and output paths must differ')
            with open(args.input, 'rb') as f:
                wire = f.read(1048577)
            if len(wire) > 1048576:
                raise ValueError('input exceeds 1 MiB')
            report = collect_chat([wire])
            code = 0 if report['status'] == 'complete' else 1
        else:
            report = demo_report()
            code = 0 if report['reference']['status'] == 'pass' and report['broken_control']['status'] == 'fail' else 1
        text = json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False) + '\n'
        if args.output:
            _write(args.output, text, args.force)
        try:
            print(_summarize(report) if args.summary else text, end='', flush=True)
        except OSError:
            # Avoid a second failed flush changing the exit code at shutdown.
            stdout_fd = sys.stdout.fileno()
            devnull = os.open(os.devnull, os.O_WRONLY)
            if devnull != stdout_fd:
                try:
                    os.dup2(devnull, stdout_fd)
                finally:
                    os.close(devnull)
            raise
        return code
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        detail = str(exc).encode('ascii', 'backslashreplace').decode('ascii')
        print(f'streamcontract: {detail}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
