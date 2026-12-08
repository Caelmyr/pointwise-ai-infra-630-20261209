"""Select the single available replay slot for a shadow rollout."""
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
    # Count the currently unknown routes of each gate side per score component.
    unknown_high = {}
    unknown_low = {}
    for route in routes:
        match = fit.compare(route)
        if match.state != 'unknown':
            continue
        bucket = unknown_high if route.high else unknown_low
        bucket[match.component] = bucket.get(match.component, 0) + 1
    choices = []
    for probe in probes:
        part, _ = fit.coordinate(probe.worker)
        if part.floor == part.ceiling:
            continue  # a pinned origin leaves nothing for the check to resolve
        high = unknown_high.get(part.key, 0)
        low = unknown_low.get(part.key, 0)
        if high + low == 0:
            continue  # a check cannot resolve any currently unknown route
        # Every newly enabled count is linear in the origin, so its minimum over
        # the admitted origin interval occurs at an endpoint. At the high origin
        # endpoint the low-side unknowns enable; at the low endpoint the
        # high-side unknowns enable; hence the guaranteed minimum is the smaller.
        guaranteed = min(high, low)
        retained = rollback is not None and not probe.shared
        choices.append(Plan(probe, part.key, guaranteed, retained))
    if not choices:
        return None
    # Keep only samples no stronger alternative dominates. The deterministic
    # tie-break prefers more guaranteed enables, then a retained rollback, then
    # the lexicographically smallest sample name.
    strongest = min(
        (candidate for candidate in choices
         if not any(other is not candidate
                    and other.guaranteed >= candidate.guaranteed
                    and other.retained >= candidate.retained
                    and (other.guaranteed > candidate.guaranteed
                         or other.retained > candidate.retained)
                    for other in choices)),
        key=lambda choice: (-choice.guaranteed, not choice.retained,
                            choice.probe.sample))
    return strongest
