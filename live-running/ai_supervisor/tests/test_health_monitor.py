import json
import os
import tempfile
import unittest
from unittest.mock import patch

from ai_supervisor import health_monitor


class HealthMonitorTests(unittest.TestCase):
    @patch("ai_supervisor.health_monitor._http_probe", return_value={"status": "online", "http_status": 200})
    @patch("ai_supervisor.health_monitor._pm2_probe", return_value={"status": "ok", "processes": {}})
    @patch("ai_supervisor.health_monitor._memory_probe", return_value={"status": "ok", "used_percent": 45})
    @patch("ai_supervisor.health_monitor._disk_probe", return_value={"status": "ok", "used_percent": 40})
    @patch("ai_supervisor.health_monitor._backup_probe", return_value={"status": "fresh", "age_hours": 1})
    def test_collect_health_reports_without_taking_actions(self, *_mocks):
        result = health_monitor.collect_health(base_dir="/tmp")
        self.assertEqual(result["mode"], "read_only")
        self.assertEqual(result["alerts"], [])
        self.assertEqual(result["actions_taken"], [])

    @patch("ai_supervisor.health_monitor._http_probe", return_value={"status": "unreachable"})
    @patch("ai_supervisor.health_monitor._pm2_probe", return_value={"status": "degraded", "processes": {}})
    @patch("ai_supervisor.health_monitor._memory_probe", return_value={"status": "ok", "used_percent": 94})
    @patch("ai_supervisor.health_monitor._disk_probe", return_value={"status": "ok", "used_percent": 96})
    @patch("ai_supervisor.health_monitor._backup_probe", return_value={"status": "stale"})
    def test_collect_health_flags_failures_and_high_resource_usage(self, *_mocks):
        result = health_monitor.collect_health(base_dir="/tmp")
        self.assertGreaterEqual(len(result["alerts"]), 5)
        self.assertEqual(result["actions_taken"], [])

    @patch("ai_supervisor.health_monitor.subprocess.check_output")
    def test_pm2_probe_reads_json_without_running_mutating_command(self, check_output):
        check_output.return_value = json.dumps([
            {"name": "apu-server", "pm2_env": {"status": "online", "restart_time": 2, "pm_uptime": 123}},
            {"name": "apu-telegram", "pm2_env": {"status": "online"}},
            {"name": "apu-whatsapp", "pm2_env": {"status": "stopped"}},
        ]).encode()
        result = health_monitor._pm2_probe()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["processes"]["apu-server"]["restart_count"], 2)
        self.assertEqual(check_output.call_args.args[0], ["pm2", "jlist"])

    def test_backup_marker_age_is_reported_read_only(self):
        with tempfile.NamedTemporaryFile() as marker:
            result = health_monitor._backup_probe(marker.name)
            self.assertIn(result["status"], ("fresh", "stale"))
            self.assertTrue(os.path.exists(marker.name))


if __name__ == "__main__":
    unittest.main()
