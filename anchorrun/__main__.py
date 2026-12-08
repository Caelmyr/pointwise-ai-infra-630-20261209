import argparse
from contextlib import nullcontext
from pathlib import Path
import sys

from .wire import run


def main(argv=None):
    cli = argparse.ArgumentParser(prog='python3 -m anchorrun', description='Reconcile a shadow inference rollout')
    cli.add_argument('input', nargs='?', default='-', help='newline-delimited records or - for stdin')
    args = cli.parse_args(argv)
    try:
        context = nullcontext(sys.stdin.buffer) if args.input == '-' else Path(args.input).open('rb')
        with context as source:
            return run(source, sys.stdout.buffer)
    except OSError as error:
        print(error.strerror or str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
