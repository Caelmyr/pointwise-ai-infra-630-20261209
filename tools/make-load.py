#!/usr/bin/env python3
"""Build deterministic replay input for a rollout with many shadow routes."""
import argparse
from itertools import islice
import json
import sys

LIMIT = 10**13
PACKET = 400


def event(op, batch, **values):
    return {'op': op, 'batch': batch, **values}


def opening(name, preset):
    workers = [{'id':'audit', 'min':0, 'max':0},
               {'id':'east', 'min':-LIMIT, 'max':LIMIT},
               {'id':'east-b', 'min':-LIMIT+7, 'max':LIMIT+7},
               {'id':'bulk', 'min':-LIMIT, 'max':LIMIT}]
    anchors = [{'a':'east', 'b':'east-b', 'left':512, 'right':519}]
    probes = [{'worker':'east-b','sample':'rescan-east','local':31,'shared':preset == 'shared'},
              {'worker':'bulk','sample':'rescan-bulk','local':31,'shared':False}]
    return event('open', name, workers=workers, anchors=anchors, probes=probes, rollback='last-good')


def east_rows(pairs):
    for index in range(pairs):
        cutoff = index * 53 - 150_001
        if index % 2:
            cutoff = -cutoff
        yield {'id':f'east-{index}.high','worker':'east','score':cutoff,'limit':0,'side':'high'}
        yield {'id':f'east-{index}.low','worker':'east-b','score':cutoff+7,'limit':0,'side':'low'}


def bulk_rows(routes):
    for index in range(routes):
        yield {'id':f'bulk-{index}','worker':'bulk','score':index-100_000,'limit':0,'side':'high'}


def audit_rows(routes):
    for index in range(routes):
        yield {'id':f'audit-{index}','worker':'audit','score':index % 3,
               'limit':1,'side':'high' if index % 5 else 'low'}


def batches(rows, size):
    source = iter(rows)
    while packet := list(islice(source, size)):
        yield packet


def preflight(name, audit_total, pair_total, bulk_total, preset, packet):
    yield opening(name,preset)
    for group in (east_rows(pair_total), bulk_rows(bulk_total), audit_rows(audit_total)):
        for routes in batches(group,packet):
            yield event('offer',name,routes=routes)
    representatives = []
    if pair_total:
        representatives += ['east-0.high','east-0.low']
    if bulk_total:
        representatives.append('bulk-0')
    if audit_total:
        representatives.append('audit-0')
    yield event('report',name,routes=representatives)
    yield event('status',name)
    yield event('issue',name)
    yield event('issue',name)
    yield event('status',name)


def command():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('preset', choices=('spare','shared'))
    parser.add_argument('--pairs', type=int, default=11_000)
    parser.add_argument('--bulk', type=int, default=31_000)
    parser.add_argument('--audit', type=int, default=7_000)
    parser.add_argument('--packet', type=int, default=PACKET)
    parser.add_argument('--batch', default='overnight')
    return parser.parse_args()


def main():
    options = command()
    counts = options.pairs, options.bulk, options.audit
    if min(counts) < 0 or 2*options.pairs + options.bulk + options.audit > 100_000:
        raise SystemExit('invalid workload size')
    if not 1 <= options.packet <= 512:
        raise SystemExit('packet must be 1 through 512')
    stream=preflight(options.batch, options.audit, options.pairs, options.bulk, options.preset, options.packet)
    for record in stream:
        sys.stdout.write(json.dumps(record,separators=(',', ':'))+'\n')


if __name__ == '__main__':
    main()
