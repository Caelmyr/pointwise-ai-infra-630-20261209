"""Coordinate registration from score pairs taken on identical requests."""
from collections import deque
from dataclasses import replace

from .model import Component, Invalid, Match


class Fit:
    def __init__(self, workers, anchors):
        self.workers = workers
        adjacency = {name: [] for name in workers}
        for anchor in anchors:
            if anchor.first not in adjacency or anchor.second not in adjacency:
                raise Invalid('worker', 'anchor worker outside snapshot')
            margin = anchor.difference
            adjacency[anchor.first].append((anchor.second, margin))
            adjacency[anchor.second].append((anchor.first, -margin))
        self.mapping = {}
        self.components = {}
        for name in adjacency:
            if name not in self.mapping:
                self._walk(name, adjacency)

    def _walk(self, root, adjacency):
        queue = deque([root])
        self.mapping[root] = (root, 0)
        low = self.workers[root].min_bias
        high = self.workers[root].max_bias
        while queue:
            here = queue.popleft()
            _, relative = self.mapping[here]
            limits = self.workers[here]
            low = max(low, limits.min_bias - relative)
            high = min(high, limits.max_bias - relative)
            for there, delta in adjacency[here]:
                origin = relative + delta
                known = self.mapping.get(there)
                if known is None:
                    self.mapping[there] = (root, origin)
                    queue.append(there)
                elif known != (root, origin):
                    raise Invalid('anchors', 'anchor cycle has conflicting score differences')
        if low > high:
            raise Invalid('anchors', 'no shared origin satisfies worker bounds')
        self.components[root] = Component(root, low, high)

    def coordinate(self, worker):
        if worker not in self.mapping:
            raise Invalid('worker', 'worker outside snapshot')
        root, relative = self.mapping[worker]
        return self.components[root], relative

    def compare(self, route):
        part, relative = self.coordinate(route.worker)
        # canonical = local - origin; origin ranges over the admitted component
        # bounds, so the canonical score keeps the exact integer interval below.
        low = route.score - relative - part.ceiling
        high = route.score - relative - part.floor
        return Match(route, part.key, low, high)

    def constrain(self, worker, local, canonical):
        part, relative = self.coordinate(worker)
        measured = local - canonical - relative
        if not part.floor <= measured <= part.ceiling:
            raise Invalid('reference', 'measured origin outside admitted score range')
        self.components[part.key] = replace(part, floor=measured, ceiling=measured)
