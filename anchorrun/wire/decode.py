"""Strict request shapes, bounded lines, and JSON decoding."""
import json
import re

from anchorrun.fit import Anchor, Invalid, Route, Worker
from anchorrun.release import Probe

I64 = (-(1 << 63), (1 << 63) - 1)
LABEL = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_:.\-]{0,63}\Z')
MAX_LINE = 256 * 1024


def fields(record, names):
    if not isinstance(record, dict) or set(record) != set(names.split()):
        raise Invalid('shape', 'unexpected object fields')
    return record


def label(value):
    if not isinstance(value, str) or not LABEL.fullmatch(value):
        raise Invalid('name', 'invalid identifier')
    return value


def scalar(value):
    if type(value) is not int or not I64[0] <= value <= I64[1]:
        raise Invalid('integer', 'signed 64-bit integer required')
    return value


def canonical_score(value):
    maximum = I64[1] - I64[0]
    if type(value) is not int or not -maximum <= value <= maximum:
        raise Invalid('integer', 'canonical score is outside the exact difference range')
    return value


def items(value, limit, what):
    if not isinstance(value, list) or len(value) > limit:
        raise Invalid('range', f'{what} exceeds allowed size')
    return value


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Invalid('duplicate', 'duplicate JSON member')
        result[key] = value
    return result


def decode(line):
    if line is None:
        raise Invalid('length', 'request line exceeds wire limit')
    try:
        event = json.loads(line.decode('utf-8'), object_pairs_hook=unique_pairs)
    except (ValueError, RecursionError) as err:
        if isinstance(err, Invalid):
            raise
        raise Invalid('json', 'invalid request encoding') from err
    if not isinstance(event, dict):
        raise Invalid('shape', 'request must be an object')
    return event


def request_lines(source):
    while data := source.readline(MAX_LINE + 2):
        if data.endswith(b'\n'):
            row = data.removesuffix(b'\n').removesuffix(b'\r')
            yield row if len(row) <= MAX_LINE else None
        elif len(data) <= MAX_LINE:
            yield data
            return
        else:
            while data and not data.endswith(b'\n'):
                data = source.readline(MAX_LINE + 2)
            yield None


def worker_list(source):
    workers = {}
    for row in items(source, 256, 'workers'):
        fields(row, 'id min max')
        name, lo, hi = label(row['id']), scalar(row['min']), scalar(row['max'])
        if lo > hi:
            raise Invalid('range', 'worker origin bounds are reversed')
        if name in workers:
            raise Invalid('duplicate', 'worker already registered')
        workers[name] = Worker(name, lo, hi)
    if not workers:
        raise Invalid('range', 'snapshot has no workers')
    return workers


def anchor_list(source):
    result = []
    for row in items(source, 1024, 'anchors'):
        fields(row, 'a b left right')
        result.append(Anchor(label(row['a']), label(row['b']), scalar(row['left']), scalar(row['right'])))
    return result


def probe_list(source):
    result, samples = [], set()
    for row in items(source, 256, 'probe samples'):
        fields(row, 'worker sample local shared')
        sample = label(row['sample'])
        if sample in samples:
            raise Invalid('duplicate', 'probe sample already registered')
        if type(row['shared']) is not bool:
            raise Invalid('shape', 'shared must be boolean')
        result.append(Probe(label(row['worker']), sample, scalar(row['local']), row['shared']))
        samples.add(sample)
    return result


def route_list(source):
    routes = []
    for row in items(source, 512, 'packet routes'):
        fields(row, 'id worker score limit side')
        if row['side'] not in ('high','low'):
            raise Invalid('shape', 'invalid route direction')
        routes.append(Route(label(row['id']), label(row['worker']), scalar(row['score']),
                            scalar(row['limit']), row['side'] == 'high'))
    return routes
