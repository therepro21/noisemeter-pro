import queue
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
import numpy as np
from backend.monitor import NoiseMonitor
from backend.config import load_config


class Compatibility(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        cfg = load_config(str(self.root / "settings.yaml"))
        cfg["storage"].update(audio_dir=temp.name, retention_days=0)
        self.m = NoiseMonitor(cfg, Mock())
        self.m._set_input_gain_100 = Mock(return_value={})
        self.block = np.random.default_rng(42).normal(0, .05, (self.m.blocksize, 1)).astype("float32")

    @patch("backend.monitor.sd.InputStream")
    def test_device_missing(self, stream):
        stream.side_effect = OSError("no input")
        with self.assertLogs("backend.monitor", level="ERROR"):
            self.m._run()
        self.assertIsNone(self.m.status()["db"])
        self.assertFalse(self.m.running)

    @patch("backend.monitor.sd.InputStream")
    def test_device_stalls(self, stream):
        self.m.running = True
        self.m.samples.get = Mock(side_effect=[self.block, queue.Empty()])
        with self.assertLogs("backend.monitor", level="ERROR"):
            self.m._run()
        self.assertFalse(self.m.status()["available"])
        self.assertIsNone(self.m.status()["spectrum"])
        self.assertFalse(self.m.leq_window)
        self.assertFalse(self.m.ring)

    def test_database_retry(self):
        self.m.database.add_measurements.side_effect = [OSError("disk full"), None]
        self.m._buffer_measurement("2026-01-01T10:00:10", 50, 49)
        with self.assertLogs("backend.monitor", level="ERROR"):
            self.m.flush_measurements()
        self.assertEqual(len(self.m.measurement_buffer), 1)
        self.m.flush_measurements()
        self.assertFalse(self.m.measurement_buffer)

    def test_mqtt_error_does_not_stop_audio(self):
        self.m.on_measurement = Mock(side_effect=OSError("offline"))
        with self.assertLogs("backend.monitor", level="ERROR"):
            for _ in range(4):
                self.m._process(self.block)
        self.assertEqual(len(self.m.measurement_buffer), 1)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs FFmpeg")
    def test_segmented_recording(self):
        self.m.config["audio"].update(pre_roll_seconds=0, post_roll_seconds=0, max_recording_segment_seconds=1)
        self.m._active_period = lambda now: dict(name="Test", threshold_db=10)
        for _ in range(8):
            self.m._process(self.block)
        self.m._finish_recording()
        event = self.m.database.add_event.call_args.args[0]
        self.assertEqual(event["duration_seconds"], 2)
        self.assertEqual(len(event["audio_files"]), 2)
        for name in event["audio_files"]:
            self.assertGreater((self.root / name).stat().st_size, 100)
