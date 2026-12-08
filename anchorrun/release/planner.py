"""Select the single available replay slot for a shadow rollout."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json


@dataclass(frozen=True, slots=True)
class Probe:
    worker: str
    sample: str
    local: int
    shared: bool


@dataclass(frozen=True, slots=True)
class Plan:
    probe: Probe
    group: str
    guaranteed: int
    retained: bool

    def public(self):
        return {'worker': self.probe.worker, 'sample': self.probe.sample,
                'guaranteed': self.guaranteed, 'retained': self.retained}


def token_for(generation, batch, probe):
    fields = [generation, batch, probe.worker, probe.sample, probe.local, probe.shared]
    key = json.dumps(fields, ensure_ascii=True, separators=(',', ':')).encode('ascii')
    return sha256(key).hexdigest()


def plan(fit, routes, probes, rollback):
    sizes = Counter()
    for route in routes:
        group, _ = fit.coordinate(route.worker)
        sizes[group.key] += 1
    choices = []
    for probe in probes:
        group, _ = fit.coordinate(probe.worker)
        if group.floor == group.ceiling or not sizes[group.key]:
            continue
        retained = rollback is not None and not probe.shared
        choices.append(Plan(probe, group.key, sizes[group.key], retained))
    if not choices:
        return None
    return min(choices, key=lambda choice: (-choice.guaranteed, choice.probe.sample))
