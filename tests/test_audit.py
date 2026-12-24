import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np

from backend.app import create_app
from backend.config import load_config, save_config


class AuditTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "config.yaml"
        config = load_config(str(path))
        config["storage"].update(database=str(path.with_suffix(".db")), calibration_dir=temp.name, retention_days=0)
        config["audio"]["calibration_files"]["0"] = "previous.sen"
        save_config(str(path), config)
        app = create_app(str(path))
        self.monitor = app.extensions["monitor"]
        self.client = app.test_client()

    def test_single_profile_and_rejected_replacement(self):
        def upload(contents):
            return self.client.post("/api/config/calibration-file", data={"file": (io.BytesIO(contents), "test.csv")})
        self.assertEqual(upload(b"80,0.4\n1000,-0.4").status_code, 200)
        self.assertEqual(upload(b"invalid").status_code, 400)
        self.monitor.reload_calibration()
        self.assertEqual(self.monitor.calibration.corrections.tolist(), [-0.4, 0.4])

    def test_rolling_mqtt_and_second_intervals(self):
        m = self.monitor
        m.on_measurement = Mock()
        rng = np.random.default_rng(42)
        for n in range(8):
            m._process(rng.normal(size=(m.blocksize, 1)) * (0.01 if n < 4 else 0.1))
        self.assertEqual(m.on_measurement.call_count, 2)
        self.assertAlmostEqual(m.on_measurement.call_args.args[2], m.current_leq_db)
        self.assertGreater(m.measurement_buffer[-1][2], m.current_leq_db + 2)

    def test_installed_versions(self):
        from importlib.metadata import version
        data = self.client.get("/api/versions").get_json()
        packages = {key.lower(): value for key, value in data["packages"].items()}
        self.assertEqual(packages["werkzeug"], version("Werkzeug"))
        self.assertEqual(packages["numpy"], np.__version__)

    def test_counts(self):
        self.assertEqual(self.client.get("/api/event-counts").json, dict(day=0, week=0, month=0, year=0))

    def test_update_failure(self):
        with patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.assertIn("check_error", self.client.get("/api/update").json)
        self.assertEqual(self.client.post("/api/update").status_code, 403)
