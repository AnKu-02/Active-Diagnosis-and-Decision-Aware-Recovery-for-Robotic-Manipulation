"""Offline CLI. Does not connect to or move a robot."""
import argparse
import json
import os
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from . import __version__
from .core import Scenario
from .trial import replay_trial


def _capture_evidence(directory, log_path):
    from .evidence import inspect_capture

    try:
        evidence = inspect_capture(directory)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Cannot verify capture {}: {}".format(directory, exc)) from exc
    evidence["directory"] = str(directory.resolve())
    if log_path:
        try:
            evidence["directory_relative_to_log"] = os.path.relpath(directory, Path(log_path).parent)
        except ValueError:
            # Windows paths on different drives have no relative form.
            pass
    return evidence


def main():
    parser = argparse.ArgumentParser(description="TRACE offline planner (NO hardware commands)")
    parser.add_argument("--scenario", default="config/illustrative_pick.json")
    parser.add_argument("--probe", help="Operator-observed probe, AFTER a supervised real-world test")
    parser.add_argument("--outcome", help="Observed outcome of that probe")
    parser.add_argument("--log", help="Optional output JSON path")
    parser.add_argument("--capture", type=Path, help="Saved directory containing observation.json and frame.jpg")
    parser.add_argument("--trial", type=Path, help="JSON with task label, capture paths and ordered diagnostic outcomes")
    parser.add_argument("--capture-note", help="Operator context for the saved capture")
    parser.add_argument("--failure-label", help="Operator's description of an actual failure associated with --capture")
    args = parser.parse_args()
    if bool(args.probe) != bool(args.outcome):
        parser.error("--probe and --outcome must be provided together")
    failure_label = args.failure_label.strip() if args.failure_label is not None else None
    if args.failure_label is not None and (not args.capture or not failure_label):
        parser.error("--failure-label requires a capture and a nonempty description")
    if args.capture_note and not args.capture:
        parser.error("--capture-note requires --capture")
    if args.capture and args.probe and not failure_label:
        parser.error("A probe outcome for a capture requires --failure-label")
    if args.trial and (args.probe or args.failure_label is not None):
        parser.error("Record labels and diagnostic outcomes inside --trial when using it")

    capture_paths = {}
    try:
        scenario_bytes = Path(args.scenario).read_bytes()
        data = json.loads(scenario_bytes)
        model = Scenario(data)
        if args.trial:
            trial_bytes = args.trial.read_bytes()
            trial = json.loads(trial_bytes)
            replay = replay_trial(model, trial)
            if trial["source"] == "hypothetical" and args.capture:
                parser.error("Hypothetical trials cannot include a real capture")
            from .evidence import trial_capture_paths

            capture_paths = trial_capture_paths(trial, args.trial.parent)
            if args.capture and "before" in capture_paths:
                parser.error("Use trial captures.before and captures.after without --capture")
            recommendation = replay["result"]
        else:
            belief = model.update(model.prior, args.probe, args.outcome) if args.probe else model.prior
            recommendation = model.recommend(belief)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    if args.probe:
        # Preserve the original single-probe CLI behavior for existing callers.
        recovery = model.recovery(belief)
        recommendation["recommendation_type"] = "recover"
        recommendation["recommendation"] = recovery.action
        recommendation["note"] = "After one observed probe, choose a recovery or abstain."
    record = {"timestamp_utc": datetime.now(timezone.utc).isoformat(),
              "scenario": model.name, "model_status": data.get("model_status", "unspecified"),
              "observation": {"probe": args.probe, "outcome": args.outcome} if args.probe else None,
              "result": recommendation,
              "disclaimer": "This is a non-actuating recommendation using supplied model assumptions, not a measured robot result."}
    try:
        evidence = _capture_evidence(args.capture, args.log) if args.capture else None
        trial_evidence = {phase: _capture_evidence(path, args.log) for phase, path in capture_paths.items()}
    except ValueError as exc:
        parser.error(str(exc))
    if args.capture or args.trial:
        experiment = {
            "schema_version": 1,
            "trace_version": __version__,
            "capture_note": args.capture_note,
            "scenario_sha256": sha256(scenario_bytes).hexdigest(),
            "scenario_model": data,
            "capture": evidence,
        }
        if args.trial:
            experiment.update({
                "schema_version": 2,
                "source": trial["source"],
                "result_scope": "algorithm_test_only" if trial["source"] == "hypothetical" else "operator_recorded_advisory",
                "trial_sha256": sha256(trial_bytes).hexdigest(),
                "trial_input": trial,
                "reasoning_sequence": replay["sequence"],
                "policy_assumptions": [
                    "The failure label selects the failure model and its prior.",
                    "Probe outcomes are conditionally independent given the failure hypothesis.",
                    "Each probe is eligible at most once per trial. Ranking uses one-step net EVSI.",
                ],
            })
            if trial_evidence:
                experiment["captures"] = trial_evidence
        else:
            experiment.update({
                "case_status": "operator_labeled_failure" if failure_label else "unlabeled_baseline",
                "operator_failure_label": failure_label,
                "result_scope": "failure_case_advisory" if failure_label else "conditional_model_preview",
                "belief_source": "manual_probe_outcome" if args.probe else "scenario_prior",
            })
        record["experiment"] = experiment
    output = json.dumps(record, indent=2)
    if args.log:
        dest = Path(args.log)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if args.capture or args.trial:
            try:
                with dest.open("x", encoding="utf-8") as handle:
                    handle.write(output + "\n")
            except FileExistsError:
                parser.error("Experiment log already exists: {}".format(dest))
        else:
            dest.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
