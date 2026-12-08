"""A single snapshot, its candidate rollout, and the available previous release."""
from collections import Counter
from dataclasses import dataclass

from anchorrun.fit import Fit, Invalid

from .planner import plan, token_for


@dataclass(frozen=True, slots=True)
class Issued:
    chosen: object
    token: str

    def public(self):
        return dict(self.chosen.public(), token=self.token)


class Batch:
    def __init__(self, label, generation, workers, anchors, probes, rollback):
        self.label = label
        self.generation = generation
        self.fit = Fit(workers, anchors)
        self.routes = {}
        self.probes = probes
        for probe in probes:
            self.fit.coordinate(probe.worker)
        self.rollback = rollback
        self.issued = None
        self.resolved = None
        self.reverted = False

    def add(self, routes):
        if self.issued or self.reverted:
            raise Invalid('closed', 'no new routes after issue or rollback')
        seen = {}
        for route in routes:
            self.fit.coordinate(route.worker)
            if route.label in seen or route.label in self.routes:
                raise Invalid('duplicate', 'route already present')
            seen[route.label] = route
        if len(self.routes) + len(seen) > 100_000:
            raise Invalid('range', 'batch exceeds route limit')
        self.routes.update(seen)
        return len(seen)

    def issue(self):
        if self.reverted:
            raise Invalid('reverted', 'snapshot was rolled back')
        if self.issued:
            return {'state': 'replay', 'probe': self.issued.public()}
        selected = plan(self.fit, self.routes.values(), self.probes, self.rollback)
        if selected is None:
            return {'state': 'no_probe', 'probe': None}
        token = token_for(self.generation, self.label, selected.probe)
        self.issued = Issued(selected, token)
        if selected.probe.shared:
            self.rollback = None
        return {'state': 'issued', 'probe': self.issued.public()}

    def complete(self, token, sample, reference):
        if self.reverted or self.issued is None or token != self.issued.token:
            raise Invalid('stale', 'no matching live replay')
        candidate = self.issued.chosen.probe
        if sample != candidate.sample:
            raise Invalid('sample', 'reference score belongs to another sample')
        if self.resolved is not None:
            if reference != self.resolved:
                raise Invalid('conflict', 'a different score was already confirmed')
            return 'replay'
        self.fit.constrain(candidate.worker, candidate.local, reference)
        self.resolved = reference
        return 'completed'

    def restore(self, proof):
        if self.reverted:
            raise Invalid('reverted', 'snapshot was already rolled back')
        if self.rollback is None:
            raise Invalid('unavailable', 'no retained rollback receipt')
        if self.rollback != proof:
            raise Invalid('receipt', 'rollback receipt does not match')
        self.reverted = True
        return 'restored'

    def report(self, labels):
        if self.reverted:
            raise Invalid('reverted', 'snapshot was rolled back')
        matches = []
        for label in labels:
            if label not in self.routes:
                raise Invalid('missing', 'unknown route')
            matches.append(self.fit.compare(self.routes[label]).public())
        return matches

    def tally(self):
        counts = Counter({'enable': 0, 'hold': 0, 'unknown': 0})
        if not self.reverted:
            counts.update(self.fit.compare(route).state for route in self.routes.values())
        return {'routes': len(self.routes), 'counts': dict(counts),
                'rollback': self.rollback if not self.reverted else None,
                'reverted': self.reverted}
