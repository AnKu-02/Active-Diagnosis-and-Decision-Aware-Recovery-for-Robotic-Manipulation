# MAiRA lab runbook

## Objective
One real observation captured and one diagnostic decision logged. **A fully autonomous recovery is not a requirement for today's first pass.**

## 0. Permission and safety
- Confirm with the authorized robot operator that robot use, setup, recording, and any experiment are approved.
- Confirm current E-stop and protective limits, work area clear, approved test object, trained robot operator present, and no people in camera frame.
- Confirm the DishMATE setup and camera still match what the old project used. Do not assume taught points are safe for a newly arranged scene.

## 1. Read-only preflight (15–30 minutes)

Use the existing DishMATE ROS/NeuraPy environment. These commands inspect the
connection and import the SDK module, but never construct a `Robot` object or
call a topic, service, action, NeuraPy movement, or RG6 method:

```bash
cd /path/to/Dishwashing_Maira
source ./activate_wsl.sh
printf 'ROS_MASTER_URI=%s\nROS_IP=%s\n' "$ROS_MASTER_URI" "$ROS_IP"
python -c 'import rospy, cv_bridge, cv2, sensor_msgs, neurapy.robot; print("read-only imports: OK")'
timeout 5s rosnode list
timeout 5s rostopic list | grep -Ei 'camera|joint_states|gripper|tool'
timeout 5s rostopic type /camera/color/image_raw
timeout 5s rostopic info /camera/color/image_raw
timeout 10s rostopic hz -w 5 /camera/color/image_raw
timeout 10s rostopic echo -n 1 /camera/color/image_raw/header
timeout 5s rostopic type /joint_states
timeout 5s rostopic info /joint_states
timeout 10s rostopic echo -n 1 /joint_states
timeout 5s rosservice list | grep -Ei 'gripper|tool'
```

If the discovered camera topic ends in `/compressed`, substitute it in the
commands above; TRACE will select `sensor_msgs/CompressedImage` automatically.
Do not invoke any service shown by the final listing. The list is only to identify
whether the RG6/tool exposes a state interface that lab staff can review.

If these work, take one **hardware-read-only** capture. This writes evidence to
the local `data` directory but only subscribes to ROS topics:

```bash
cd /path/to/TRACE
PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}" python3 scripts/capture_ros1.py \
  --camera-topic /camera/color/image_raw \
  --joint-topic /joint_states \
  --output data/baseline_01
```

Record the actual topic, camera resolution, and whether the object is visible. There is no need to run an experiment until camera data is confirmed.

## Verify and analyze a saved capture

From the TRACE directory in the same WSL environment, verify the JPEG and joint
metadata and save the offline result with its inputs:

```bash
PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}" python3 -m trace_lab.cli \
  --scenario config/illustrative_pick.json \
  --capture data/baseline_01 \
  --log logs/baseline_01.json
```

The log includes the scenario, evidence hashes, and the difference between the
ROS image and joint timestamps. The samples are collected sequentially. The
host capture timestamp uses a separate clock. With no failure label, the ranking
is a conditional preview based on the scenario priors. For a capture associated
with an actual failed pick, add `--failure-label` with the operator's description
of what was expected and what happened. Labeling the failure establishes the
case context. Use `--probe` and `--outcome` together only for an observed outcome
that matches a probe in the scenario. Keep captures and logs local.

## Clock check before trials

On 2026-12-27 the saved baseline showed a camera header 7,241.313 seconds
ahead of the WSL capture timestamp. A later check showed receive-minus-header
times of about −7,241.336 seconds for the camera and −7,241.415 seconds for
joints. Windows and WSL UTC agreed within the command timing. Both publishers
were listed on the same host, and `/use_sim_time` was unset. The publisher host's
clock and the drivers' stamp sources still need to be checked. Retain the raw
times. Use trial IDs and operator-recorded event order to associate captures
until the relevant clocks have been verified.

In the activated lab WSL environment, sample the same offsets before and after the trial:

```bash
date -u --iso-8601=ns
timeout 5s rosparam get /use_sim_time
timeout -s INT 5s rostopic delay -w 20 /camera/color/image_raw
timeout -s INT 5s rostopic delay -w 20 /joint_states
```

Ask the lab operator to run `date -u --iso-8601=ns` and
`timedatectl show -p NTPSynchronized -p Timezone` on the publisher host while the WSL
checks run. Compare its UTC to the subscriber's UTC and the ROS headers. If the
hosts agree while headers differ, check the camera and joint publishers' stamp
sources with the lab owner. Record any clock correction separately if the lab
makes one. Keep original headers and host timestamps in every capture.

## Supervised pick-and-place protocol for 2026-12-28

1. **Confirm the action and fixture.** The authorized operator identifies one existing DishMATE pick-and-place cycle already validated for the current tool, object, rack, poses and speed. Record the skill identifier and those settings. Treat repository defaults as candidates. DishMATE documents its full sorting routine as unvalidated. If no cycle is currently approved, collect stationary evidence only.
2. **Capture and label.** Run the read-only capture command above before and after the operator's approved cycle, using a unique trial ID and phase in each output directory. Capture a reference success first if one occurs. Success means the object lifts and reaches the designated place. For a naturally occurring failure, record the first failed phase, expected and actual behavior, operator, and before/after evidence paths. Record uncertain labels for review separately from the success/failure trial inputs.
3. **Rank eligible diagnostics.** Start the trial with `diagnostic_outcomes` empty. Include only probe IDs with an operator-approved, observable action in `available_probes`. Reviewing existing footage for visible slip or pose offset is sufficient when the view supports it. If the operator approves no mapping, use `[]` and record that constraint. Recovery IDs are advisory and require an independently validated lab action before any physical use.
4. **Record the result.** Record the probe and outcome IDs exactly as defined by the scenario, along with an observation note and evidence path. If the view is inconclusive, document it in the notes and leave the outcome unentered. An inconclusive view does not qualify as a negative observation. Save a new log with the recorded outcome and check what changed in the posterior. Repeat only for a remaining approved diagnostic with an interpretable outcome.
5. **Archive the trial.** Keep the case JSON, before/after data, diagnostic evidence, and each decision log under the same lab-private trial ID. Record the operator's final disposition even when the planner suggests a recovery. Treat the illustrative model as a demonstration of the workflow while the lab gathers evidence to estimate its parameters.

Use the structure of `config/hypothetical_pick_trial.json` to create the real
case file. Set `source` to `operator_recorded`, enter the actual `success` or
`failure` label and note under `task_observation`, and replace the example
outcomes with observed results as they become available. From `trace-lab`, run:

```bash
PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}" python3 -m trace_lab.cli \
  --scenario config/illustrative_pick.json \
  --trial data/trial_01.json --capture data/trial_01_after \
  --log logs/trial_01_initial.json
```

After updating the case with a recorded diagnostic outcome, use a new log path
such as `logs/trial_01_after_probe_1.json`. Every log embeds the case input and
scenario assumptions used in that replay. Adding `--capture` verifies the
primary image and joint sample. Reference any additional evidence in the case
notes and keep all files local.
