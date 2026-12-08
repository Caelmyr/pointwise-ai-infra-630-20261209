"""A frozen set of export heads with local scoring origins."""
from dataclasses import dataclass


class Invalid(ValueError):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code


@dataclass(frozen=True, slots=True)
class Worker:
    label: str
    min_bias: int
    max_bias: int


@dataclass(frozen=True, slots=True)
class Anchor:
    first: str
    second: str
    first_score: int
    second_score: int

    @property
    def difference(self):
        return self.second_score - self.first_score


@dataclass(frozen=True, slots=True)
class Route:
    label: str
    worker: str
    score: int
    limit: int
    high: bool

    def passes(self, canonical_score):
        return (canonical_score >= self.limit) == self.high


@dataclass(frozen=True, slots=True)
class Component:
    key: str
    floor: int
    ceiling: int


@dataclass(frozen=True, slots=True)
class Match:
    route: Route
    component: str
    low: int
    high: int

    @property
    def state(self):
        left = self.route.passes(self.low)
        right = self.route.passes(self.high)
        if left != right:
            return 'unknown'
        return 'enable' if left else 'hold'

    def public(self):
        return {'route': self.route.label, 'worker': self.route.worker,
                'low': self.low, 'high': self.high, 'state': self.state}
