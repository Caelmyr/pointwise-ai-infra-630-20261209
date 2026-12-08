#!/usr/bin/env python3
"""Check a delivered stream against its input order and account for rollouts."""
import argparse
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
import json
from itertools import zip_longest
from pathlib import Path
import sys


def read_json(line):
    if line is None:
        raise ValueError('stream is incomplete')
    value = json.loads(line)
    if not isinstance(value, dict):
        raise ValueError('expected a JSON object')
    return value


class Review:
    def __init__(self):
        self.hash = sha256()
        self.op_counts = Counter()
        self.codes = Counter()
        self.rollouts = []
        self.last_generation = 0
        self.items = 0
        self.last_id = None
        self.route_count = 0
        self.last_probe = None

    def errors(self, receipt, number):
        if receipt.get('line') != number:
            raise ValueError('error refers to a different line')
        code = receipt.get('error')
        if not isinstance(code,str) or not code:
            raise ValueError('missing rejection code')
        self.codes[code]+=1

    def verify_match(self, expected, receipt):
        if (expected is None or expected.get('op') != receipt.get('op')
                or expected.get('batch') != receipt.get('batch')):
            raise ValueError('receipt does not belong to the submitted operation')
        generation=receipt.get('generation')
        if type(generation) is not int or generation<1:
            raise ValueError('invalid generation')
        next_generation = self.last_generation + (receipt['op']=='open')
        if generation!=next_generation:
            raise ValueError('generation was advanced or remained unexpectedly')
        self.last_generation=generation

    def check_lifecycle(self, action, request, receipt):
        if action == 'open':
            if self.last_id is not None:
                raise ValueError('open receipt while a batch is live')
            self.last_id = receipt['batch']
            self.route_count = 0
            self.last_probe = None
            if receipt.get('workers') != len(request['workers']):
                raise ValueError('workers do not match the submitted snapshot')
            return
        if self.last_id != receipt['batch']:
            raise ValueError('receipt refers to a different live batch')
        if action == 'offer':
            if receipt.get('accepted') != len(request['routes']):
                raise ValueError('offer acceptance count is inaccurate')
            self.route_count += receipt['accepted']
        if action in ('status', 'close'):
            self.check_counts(receipt)
        if action == 'close':
            self.last_id = None

    def check_counts(self, receipt):
        if receipt.get('routes') != self.route_count:
            raise ValueError('incorrect total route count')
        counts = receipt.get('counts')
        if not isinstance(counts, dict) or counts.keys() != {'enable', 'hold', 'unknown'}:
            raise ValueError('incomplete route counts')
        if any(type(value) is not int or value < 0 for value in counts.values()):
            raise ValueError('invalid route count')
        reverted = receipt.get('reverted')
        if type(reverted) is not bool:
            raise ValueError('incorrect rollback flag')
        if sum(counts.values()) != (0 if reverted else self.route_count):
            raise ValueError('route counts do not reconcile')
        if reverted and receipt.get('rollback') is not None:
            raise ValueError('a reverted batch still has a rollback receipt')

    def check_rows(self, request, receipt):
        ids = []
        for row in receipt['reports']:
            lo, hi = row['low'], row['high']
            if type(lo) is not int or type(hi) is not int or lo > hi:
                raise ValueError('invalid signed score bounds')
            if row.get('state') not in ('enable', 'hold', 'unknown'):
                raise ValueError('missing gate state')
            if row['state'] == 'unknown' and lo == hi:
                raise ValueError('one exact score cannot leave a gate unknown')
            ids.append(row['route'])
        if ids != request.get('routes'):
            raise ValueError('requested routes do not match delivered routes')

    def is_probe(self, receipt):
        state=receipt.get('state')
        if state not in ('issued','replay','no_probe'):
            raise ValueError('unexpected issue status')
        probe=receipt.get('probe')
        if state=='no_probe' and probe is not None:
            raise ValueError('unexpected probe')
        if state!='no_probe':
            if not isinstance(probe,dict) or type(probe.get('retained')) is not bool:
                raise ValueError('missing replay decision')
            for key in ('sample', 'worker'):
                if not isinstance(probe.get(key), str) or not probe[key]:
                    raise ValueError('missing selected sample identity')
            key = probe.get('token')
            if not isinstance(key, str) or len(key) != 64 or any(ch not in '0123456789abcdef' for ch in key):
                raise ValueError('invalid replay token')
            if type(probe.get('guaranteed')) is not int or probe['guaranteed']<0:
                raise ValueError('invalid guarantee')
        if state=='replay' and self.last_probe!=probe:
            raise ValueError('replay changed the issued probe')
        if state=='issued':
            if self.last_probe is not None:
                raise ValueError('a second probe was issued')
            self.last_probe=probe
            self.rollouts.append({'batch':receipt['batch'],'generation':receipt['generation'],
                                  'worker':probe.get('worker'),'guaranteed':probe['guaranteed'],
                                  'retained':probe['retained']})

    def review_line(self, request, received, number):
        if received is None or not received.endswith(b'\n'):
            raise ValueError('receipt is incomplete')
        receipt=read_json(received)
        self.hash.update(received)
        self.items+=1
        if receipt.get('ok') is False:
            self.errors(receipt,number)
            return
        if receipt.get('ok') is not True:
            raise ValueError('missing status flag')
        expected=read_json(request) if request is not None else None
        self.verify_match(expected,receipt)
        action=receipt['op']
        self.op_counts[action]+=1
        self.check_lifecycle(action,expected,receipt)
        if action=='issue':
            self.is_probe(receipt)
        if action=='report':
            self.check_rows(expected,receipt)

    def output(self):
        return {'total':self.items,'operations':dict(self.op_counts),'rejected':dict(self.codes),
                'rollouts':self.rollouts,'sha256':self.hash.hexdigest()}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path)
    parser.add_argument('receipts',nargs='?',default='-')
    args=parser.parse_args()
    review=Review(); number=0
    try:
        with ExitStack() as stack:
            requests=stack.enter_context(args.input.open('rb'))
            results=sys.stdin.buffer if args.receipts=='-' else stack.enter_context(Path(args.receipts).open('rb'))
            for number,(request,receipt) in enumerate(zip_longest(requests,results),1):
                if request is None:
                    raise ValueError('receipt has no input line')
                review.review_line(request,receipt,number)
        print(json.dumps(review.output(),sort_keys=True))
    except (OSError,ValueError,AttributeError,KeyError,TypeError) as error:
        print(f'line {number}: {error}',file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':
    raise SystemExit(main())
