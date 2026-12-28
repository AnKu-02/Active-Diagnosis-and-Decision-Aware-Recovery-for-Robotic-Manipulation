import unittest

from trace_lab.grip_check import GripCheckStopped, stop_after_close_attempt


class TestOfflineGripCheck(unittest.TestCase):
    def exercise_sequence(self, close_result):
        actions = []

        def fake_close():
            actions.append("close")
            if isinstance(close_result, Exception):
                raise close_result
            return close_result

        # Model the legacy sequence's normal continuation and unconditional
        # return-home on normal completion, with no robot access.
        def fake_pick():
            stop_after_close_attempt(fake_close)
            actions.extend(["second_close", "lift", "transfer", "release"])

        with self.assertRaises(GripCheckStopped) as stopped:
            fake_pick()
            actions.append("return_home")

        self.assertEqual(actions, ["close"])
        return stopped.exception

    def test_acknowledged_close_stops_before_lift(self):
        result = self.exercise_sequence(True)
        self.assertEqual(result.outcome, "close_acknowledged")

    def test_false_or_missing_feedback_stops_before_lift(self):
        for feedback in (False, None, 1):
            with self.subTest(feedback=feedback):
                result = self.exercise_sequence(feedback)
                self.assertEqual(result.outcome, "close_unconfirmed")

    def test_close_exception_stops_and_keeps_cause(self):
        timeout = TimeoutError("simulated gripper timeout")
        result = self.exercise_sequence(timeout)
        self.assertEqual(result.outcome, "close_error")
        self.assertIs(result.__cause__, timeout)


if __name__ == "__main__":
    unittest.main()
