import unittest
from unittest.mock import patch
from installer import health


@patch.object(health.time, "sleep")
@patch.object(health.Path, "read_text", side_effect=["web: {}", "3.1.3"])
@patch.object(health, "read")
class HealthTest(unittest.TestCase):
    def test_running_event(self, read, *_):
        read.return_value = {"recording": True}
        with patch.object(health.sys, "argv", ["health", "before"]), self.assertRaises(SystemExit):
            health.main()

    def test_fresh_samples(self, read, *_):
        config = {"version": "3.1.3"}
        read.side_effect = [config, {"available": True, "updated_at": "1"},
                            config, {"available": True, "updated_at": "2"}]
        with patch.object(health.sys, "argv", ["health", "audio"]):
            health.main()
        self.assertEqual(read.call_count, 4)

    def test_stalled_stream(self, read, *_):
        read.side_effect = [{"version": "3.1.3"}, {"available": True, "updated_at": "1"}] * 2
        with patch.object(health.sys, "argv", ["health", "audio"]), patch.object(
                health.time, "monotonic", side_effect=[0, 1, 2, 45]), self.assertRaises(SystemExit):
            health.main()
