"""Run batches on a serial worker, with isolated errors and fenced replays."""
import json

from anchorrun.fit import Invalid
from anchorrun.release import Batch

from .decode import (anchor_list, decode, fields, items, label, probe_list,
                     request_lines, route_list, canonical_score, worker_list)

FIELDS = {'open': 'op batch workers anchors probes rollback', 'offer':'op batch routes',
          'issue':'op batch', 'complete':'op batch token sample reference',
          'report':'op batch routes', 'rollback':'op batch receipt',
          'status':'op batch', 'close':'op batch'}


class Session:
    def __init__(self):
        self.batch = None
        self.generation = 0

    def _open(self, data, name):
        if self.batch is not None:
            raise Invalid('busy', 'close the prior batch first')
        rollback = label(data['rollback']) if data['rollback'] is not None else None
        workers = worker_list(data['workers'])
        next_generation = self.generation + 1
        batch = Batch(name, next_generation, workers, anchor_list(data['anchors']),
                      probe_list(data['probes']), rollback)
        self.batch = batch
        self.generation = next_generation
        return {'state': 'opened', 'workers': len(workers)}

    def _route(self, action, data):
        batch = self.batch
        if action == 'offer':
            return {'accepted': batch.add(route_list(data['routes']))}
        if action == 'report':
            ids = [label(value) for value in items(data['routes'], 512, 'report routes')]
            return {'reports': batch.report(ids)}
        if action == 'issue':
            return batch.issue()
        if action == 'complete':
            state = batch.complete(label(data['token']), label(data['sample']), canonical_score(data['reference']))
            return {'state': state}
        if action == 'rollback':
            return {'state': batch.restore(label(data['receipt']))}
        return batch.tally()

    def handle(self, data):
        action = data.get('op')
        if not isinstance(action, str) or action not in FIELDS:
            raise Invalid('op', 'unknown request operation')
        fields(data, FIELDS[action])
        name = label(data['batch'])
        if action == 'open':
            result = self._open(data, name)
        elif self.batch is None or name != self.batch.label:
            raise Invalid('batch', 'request does not match the current batch')
        else:
            result = self._route(action, data)
            if action == 'close':
                self.batch = None
        return dict(ok=True, op=action, batch=name, generation=self.generation, **result)


def encode(result):
    return (json.dumps(result, ensure_ascii=True, separators=(',', ':')) + '\n').encode('ascii')


def run(source, sink):
    session = Session()
    rejected = 0
    for number, line in enumerate(request_lines(source), 1):
        try:
            result = session.handle(decode(line))
        except Invalid as error:
            rejected += 1
            result = dict(ok=False, line=number, error=error.code, detail=str(error))
        sink.write(encode(result))
        sink.flush()
    return 2 if rejected else 0
