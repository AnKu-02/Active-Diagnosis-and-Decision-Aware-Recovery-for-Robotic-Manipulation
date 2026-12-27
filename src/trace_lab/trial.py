"""Replay operator-recorded or hypothetical observations through the offline planner."""
from .core import ModelError, Scenario


def _required_text(data, field):
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ModelError("{} must be a nonempty string".format(field))


def _decision(model, belief, available):
    decision = model.recommend(belief, available_probes=available)
    ranked = decision["probes"]
    most_informative = max(ranked, key=lambda score: score["information_gain_bits"], default=None)
    decision["entropy_bits"] = model.entropy(belief)
    decision["information_gain_only_baseline"] = (
        most_informative["probe"] if most_informative and most_informative["information_gain_bits"] > 1e-9 else None
    )
    if decision["recommendation"] == "abstain" and decision["recommendation_type"] == "recover":
        decision["recommendation_type"] = "abstain"
    return decision


def replay_trial(model: Scenario, trial):
    """Return decisions before and after each recorded outcome, in input order."""
    if not isinstance(trial, dict):
        raise ModelError("trial must be a JSON object")
    if trial.get("source") not in ("operator_recorded", "hypothetical"):
        raise ModelError("source must be operator_recorded or hypothetical")
    initial = trial.get("task_observation")
    if not isinstance(initial, dict) or initial.get("label") not in ("success", "failure"):
        raise ModelError("task_observation.label must be success or failure")
    _required_text(initial, "note")
    diagnostics = trial.get("diagnostic_outcomes", [])
    if not isinstance(diagnostics, list):
        raise ModelError("diagnostic_outcomes must be a list")
    available = trial.get("available_probes", list(model.probes))
    if not isinstance(available, list) or not all(isinstance(probe, str) for probe in available):
        raise ModelError("available_probes must be a list of probe names")
    if len(set(available)) != len(available) or any(probe not in model.probes for probe in available):
        raise ModelError("available_probes contains duplicate or unknown probes")
    if initial["label"] == "success":
        if diagnostics:
            raise ModelError("A successful task cannot have failure diagnostic outcomes")
        result = {"recommendation_type": "no_action", "recommendation": "no_action",
                  "belief": None, "note": "The operator labeled the task successful."}
        return {"sequence": [{"task_observation": initial, "decision": result}], "result": result}

    remaining = set(available)
    belief = model.prior
    decision = _decision(model, belief, remaining)
    sequence = [{"task_observation": initial, "decision": decision}]
    for index, observed in enumerate(diagnostics, start=1):
        if not isinstance(observed, dict):
            raise ModelError("Diagnostic outcome {} must be an object".format(index))
        for field in ("probe", "outcome", "note"):
            _required_text(observed, field)
        probe, outcome = observed["probe"], observed["outcome"]
        if probe not in remaining:
            raise ModelError("Diagnostic outcome {} uses an unknown, unavailable or already used probe: {}".format(index, probe))
        probability = model.outcome_probability(belief, probe, outcome)
        posterior = model.update(belief, probe, outcome)
        remaining.remove(probe)
        followed = decision["recommendation_type"] == "probe" and decision["recommendation"] == probe
        decision = _decision(model, posterior, remaining)
        sequence.append({"diagnostic_observation": observed, "belief_before": belief,
                         "outcome_probability": probability, "followed_recommendation": followed,
                         "decision": decision})
        belief = posterior
    return {"sequence": sequence, "result": decision}
