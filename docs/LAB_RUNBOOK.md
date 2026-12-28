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

## Supervised pick-and-place protocol

### First reference trial

1. The authorized operator identifies one existing DishMATE pick-and-place cycle already validated for the current tool, object, rack, poses and speed. Record the skill identifier and these settings. DishMATE documents its full sorting routine as unvalidated. If no cycle is currently approved, collect stationary evidence only.
2. With the robot stationary and the work area visible, take a before capture from the activated WSL environment. Choose a new trial ID for each attempt.

   ```bash
   cd /path/to/TRACE
   export PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}"
   TRIAL=maira_20261228_reference_01
   python3 scripts/capture_ros1.py --output "data/$TRIAL/before"
   ```

3. The operator runs the approved cycle through the existing DishMATE workflow and observes whether the object lifted and reached the placement target. When the cycle is finished and the robot is stationary, take the after capture. Fill in the case file with the trial ID, operator identifier, skill, object, placement target, setup, and what the operator actually observed.

   ```bash
   python3 scripts/capture_ros1.py --output "data/$TRIAL/after"
   cp -n config/maira_trial_template.json "data/$TRIAL/trial.json"
   nano "data/$TRIAL/trial.json"
   ```

4. Set `task_observation.label` to `success` if the placement succeeded. If the attempt failed, use `failure` and record the first failed phase and expected versus observed behavior in `task_observation.note`. Keep uncertain task labels in the trial notes until an operator can classify them. Use the same command to save the reference result or the initial failure diagnosis.

   ```bash
   python3 -m trace_lab.cli --trial "data/$TRIAL/trial.json" \
     --log "logs/${TRIAL}_initial.json"
   ```

TRACE verifies both capture directories relative to `trial.json` and embeds the
original metadata and image checksums in the log. It uses the assigned before
and after roles as event order. Clock alignment remains unverified, and a
header-to-host difference greater than five seconds is flagged in each capture.

### Record the path during an operator-guided trial

From the activated WSL environment and the same TRACE directory, choose a new
bag filename for each attempt. Start while the arm is stationary and wait for
the recorder to report that it is writing before the operator moves the arm.

```bash
rosbag record -O "data/$TRIAL/manual_path_01.bag" /joint_states /tf /tf_static
```

Once the arm is stationary again, press `Ctrl+C` to finalize the bag. Check that
the expected topics and messages are present:

```bash
rosbag info "data/$TRIAL/manual_path_01.bag"
```

Record the bag filename and the operator-reported task phase in the case notes.
The bag preserves the observed path and raw ROS timestamps. A fixed side video,
where recording is permitted, can show jaw contact, support at release, and
the final object orientation. Use the bag for offline analysis and keep it
with the lab-private trial data.

### Diagnose an observed failure

1. Before scoring a failure, leave `diagnostic_outcomes` empty and include only probe IDs with an operator-approved, observable action in `available_probes`. For example, an approved review of existing footage may support a visible slip or pose-offset check. Keep `[]` if no probe can be mapped to an approved action. Treat any resulting recovery recommendation as model advice. A recovery without a validated lab action remains unexecuted.
2. The operator carries out the approved diagnostic outside TRACE and records exactly what was visible. For a fresh stationary observation, use:

   ```bash
   python3 scripts/capture_ros1.py --output "data/$TRIAL/probe_01"
   ```

3. Add an entry to `diagnostic_outcomes` with `probe`, `outcome`, and `note`. Use exact IDs from the scenario and describe the actual observation and who recorded it. Set `capture` to `probe_01` if a new capture was taken. For review of existing footage, cite its local path or capture role in `note`. An inconclusive view belongs in the notes without an outcome code. Update the case JSON and replay to a new log:

   ```bash
   python3 -m trace_lab.cli --trial "data/$TRIAL/trial.json" \
     --log "logs/${TRIAL}_after_probe_01.json"
   ```

4. Report the posterior and the ranked follow-up, recovery or abstention. Record the operator's final disposition in the trial notes and archive the case, captures, and logs locally. The logs separate the verified artifacts and operator observations from the illustrative probabilities and utilities used to compute each recommendation.
