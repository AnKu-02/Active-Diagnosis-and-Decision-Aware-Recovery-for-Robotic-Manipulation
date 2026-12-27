# TRACE: MAiRA lab starter (v0.1)

**Goal:** Explore whether a safe, informative diagnostic action can improve a robot's recovery decision after a manipulation failure.

This is a deliberately small **offline decision engine plus read-only ROS1 capture script**. It does **NOT** control or move MAiRA. LLM hypothesis generation, computer vision inference, calibration, hardware execution, and scientific evaluation are **not implemented**.

## Why this repository exists

A normal manipulation retry does not always help because the failure cause may be unknown. TRACE represents candidate hypotheses, a belief over causes, potential diagnostic probes, observation likelihoods, candidate recovery utilities, and probe costs. It uses Bayesian updates and **expected value of sample information (EVSI)** to suggest a probe or a direct recovery. **Information gain (IG)** is also calculated as a comparison metric. These algorithms are established methods, not themselves a novel robotics result.

## Quickstart (any Python >=3.8)

```bash
# No installation or internet required
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m trace_lab.cli --scenario config/illustrative_pick.json
```

Run the deterministic offline example from `trace-lab`:

```bash
PYTHONPATH=src python3 -m trace_lab.cli --scenario config/illustrative_pick.json \
  --trial config/hypothetical_pick_trial.json --log logs/hypothetical_pick_trial.json
```

`--trial` accepts a JSON task label (`success` or `failure`), an operator note,
and an ordered list of diagnostic outcomes. The example is marked hypothetical
and uses illustrative probabilities and utilities. The log embeds both inputs
and records the prior, each outcome's probability, the posterior, and the next
recommendation. Each probe can be used once per trial. TRACE compares its net
expected value with direct recovery and records the information-gain ranking as
a baseline. The original `--probe` and `--outcome` flags keep their one-probe
behavior. See the [lab runbook](docs/LAB_RUNBOOK.md) for recording a real trial.

## Read-only lab capture (existing ROS Noetic computer)

Activate the **existing approved DishMATE ROS environment**, not a new random Python environment. Identify the correct camera topic first. Confirm the camera does not record people, confidential areas, or other sensitive material.

```bash
rostopic list | grep -E 'camera|joint_states'
rostopic hz /camera/color/image_raw
PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}" python3 scripts/capture_ros1.py \
  --camera-topic /camera/color/image_raw \
  --joint-topic /joint_states \
  --output data/baseline_01
```

The capture script uses the read-only adapter in `trace_lab.hardware`, subscribes
to an image and a joint state message, and writes a new immutable observation
folder containing `frame.jpg` and `observation.json`. The JSON includes image
metadata, a checksum, and joint position/velocity/effort when published. It
supports raw `sensor_msgs/Image` and topics ending in `/compressed`. It **never
issues commands** and refuses to overwrite an existing observation folder. If
the ROS dependencies are unavailable, run it on the lab computer that has
`rospy`, `cv_bridge`, `sensor_msgs`, and `cv2`. Do not copy proprietary software,
credentials, or confidential recordings into a public repo.

## Robot integration boundary

DishMATE's original `robot_motion.py` uses `neurapy.robot.Robot` and a database of taught joint poses. Its `pick_cycles.py` uses observe/pick/lift/via/drop sequences. The camera bridge uses ROS1 Image. The current lab setup, tool selection, trained points, gripper logic and robot state must be verified by authorized lab staff before any reused movement. **This repo does not copy or execute those functions**.

For supervised physical tests, the operator should run **only existing lab-approved taught skills or pendant actions** and log the before/after observations. Human oversight, verified workspace clearance, suitable test objects, low approved speeds, and accessible E-stop are required. No free-form LLM-generated joint targets are permitted.

## Next steps

1. Capture a baseline camera frame and a real failed-attempt observation (only with approved experiment setup).
2. Annotate what was observed and what evidence differentiates failure hypotheses.
3. Replace illustrative priors and outcome models with documented expert estimates and then calibrated empirical measurements when available.
4. Only after read-only bring-up succeeds, define a constrained adapter that can
   *request operator approval* for a named, verified lab skill. There is currently
   no execution API.
5. Repeat trials and compare diagnostic selection with direct retry, fixed probes, and IG-only selection using real test data.

See `docs/LAB_RUNBOOK.md` for today's plan.
