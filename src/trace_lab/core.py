"""Minimal transparent Bayesian planner with decision-aware diagnostic probes.

All probabilities and utility scores come from an external scenario model. The
module NEVER estimates them from a photograph or issues robot commands.
"""
from dataclasses import dataclass
from math import isfinite, log2
from typing import Dict, Mapping, Optional, Tuple


class ModelError(ValueError):
    """Invalid scenario data, such as non-normalized probabilities."""


def _probability(value, where):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not isfinite(value):
        raise ModelError("{} must be a finite number".format(where))
    if not 0 <= value <= 1:
        raise ModelError("{} must be in [0, 1]".format(where))
    return float(value)


def _distribution(dist: Mapping[str, float], labels, where):
    if set(dist) != set(labels):
        raise ModelError("{} has missing or extra keys".format(where))
    result = {k: _probability(dist[k], "{}.{}".format(where, k)) for k in labels}
    if abs(sum(result.values()) - 1) > 1e-8:
        raise ModelError("{} must sum to 1, got {}".format(where, sum(result.values())))
    return result


@dataclass(frozen=True)
class Decision:
    action: str
    value: float


class Scenario:
    """Checked scenario with mutually exclusive hypotheses and discrete probes."""

    def __init__(self, data: Mapping):
        self.name = str(data["name"])
        self.hypotheses = tuple(data["hypotheses"])
        if not self.hypotheses or len(set(self.hypotheses)) != len(self.hypotheses):
            raise ModelError("hypotheses must be unique and non-empty")
        self.prior = _distribution(data["prior"], self.hypotheses, "prior")
        self.recoveries = dict(data["recoveries"])
        if not self.recoveries or "abstain" in self.recoveries:
            raise ModelError("recoveries must be nonempty and must not redefine abstain")
        for name, utilities in self.recoveries.items():
            if set(utilities) != set(self.hypotheses):
                raise ModelError("recovery {} missing hypothesis utilities".format(name))
            for h, val in utilities.items():
                if not isinstance(val, (int, float)) or isinstance(val, bool) or not isfinite(val):
                    raise ModelError("utility {}.{} must be finite".format(name, h))
        self.probes = dict(data["probes"])
        for name, probe in self.probes.items():
            outcomes = tuple(probe["outcomes"])
            if not outcomes or len(set(outcomes)) != len(outcomes):
                raise ModelError("probe {} needs unique outcomes".format(name))
            if set(probe["likelihoods"]) != set(self.hypotheses):
                raise ModelError("probe {} missing a hypothesis".format(name))
            for h in self.hypotheses:
                _distribution(probe["likelihoods"][h], outcomes, "{}.{}".format(name, h))
            cost = probe["cost"]
            if not isinstance(cost, (int, float)) or isinstance(cost, bool) or not isfinite(cost) or cost < 0:
                raise ModelError("probe {} requires a finite nonnegative cost".format(name))

    def recovery(self, belief: Mapping[str, float]) -> Decision:
        b = _distribution(belief, self.hypotheses, "belief")
        options = [Decision("abstain", 0.0)]
        for name, utilities in self.recoveries.items():
            options.append(Decision(name, sum(b[h] * utilities[h] for h in self.hypotheses)))
        return max(options, key=lambda x: x.value)

    @staticmethod
    def entropy(belief: Mapping[str, float]) -> float:
        return -sum(p * log2(p) for p in belief.values() if p > 0)

    def outcome_probability(self, belief: Mapping[str, float], probe: str, outcome: str) -> float:
        if probe not in self.probes:
            raise ModelError("unknown probe: {}".format(probe))
        model = self.probes[probe]
        if outcome not in model["outcomes"]:
            raise ModelError("unknown outcome for probe {}: {}".format(probe, outcome))
        return sum(belief[h] * model["likelihoods"][h][outcome] for h in self.hypotheses)

    def update(self, belief: Mapping[str, float], probe: str, outcome: str) -> Dict[str, float]:
        b = _distribution(belief, self.hypotheses, "belief")
        p_outcome = self.outcome_probability(b, probe, outcome)
        if p_outcome <= 0:
            raise ModelError("impossible observation under current model")
        likelihoods = self.probes[probe]["likelihoods"]
        return {h: b[h] * likelihoods[h][outcome] / p_outcome for h in self.hypotheses}

    def score_probes(self, belief: Mapping[str, float], available_probes=None):
        b = _distribution(belief, self.hypotheses, "belief")
        baseline = self.recovery(b).value
        prior_entropy = self.entropy(b)
        scores = []
        for name, model in self.probes.items():
            if available_probes is not None and name not in available_probes:
                continue
            expected_value, expected_entropy = 0.0, 0.0
            for outcome in model["outcomes"]:
                p = self.outcome_probability(b, name, outcome)
                if p == 0:
                    continue
                posterior = self.update(b, name, outcome)
                expected_value += p * self.recovery(posterior).value
                expected_entropy += p * self.entropy(posterior)
            scores.append({
                "probe": name,
                "information_gain_bits": prior_entropy - expected_entropy,
                "net_evsi": expected_value - baseline - model["cost"],
                "probe_cost": float(model["cost"]),
            })
        return sorted(scores, key=lambda s: s["net_evsi"], reverse=True)

    def recommend(self, belief: Optional[Mapping[str, float]] = None, available_probes=None):
        b = _distribution(belief or self.prior, self.hypotheses, "belief")
        direct = self.recovery(b)
        scores = self.score_probes(b, available_probes)
        action = ("probe", scores[0]["probe"]) if scores and scores[0]["net_evsi"] > 1e-9 else ("recover", direct.action)
        return {"belief": b, "best_direct_recovery": direct.action,
                "direct_recovery_value": direct.value, "probes": scores,
                "recommendation_type": action[0], "recommendation": action[1]}
