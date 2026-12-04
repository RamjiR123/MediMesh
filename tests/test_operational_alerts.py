import unittest

from app.operational_alerts import (
    build_operational_alerts,
    filter_alerts,
    sort_alerts,
    summarize_alerts,
    validate_alert_level,
)


class OperationalAlertsTests(unittest.TestCase):
    def test_validate_alert_level_accepts_supported_levels(self):
        self.assertEqual(validate_alert_level("critical"), "critical")
        self.assertEqual(validate_alert_level(" WARNING "), "warning")
        self.assertIsNone(validate_alert_level(None))

    def test_validate_alert_level_rejects_unknown_values(self):
        with self.assertRaises(ValueError):
            validate_alert_level("info")

    def test_filter_alerts_supports_level_and_limit(self):
        alerts = [
            {"level": "warning", "metric": "one"},
            {"level": "critical", "metric": "two"},
            {"level": "warning", "metric": "three"},
        ]
        self.assertEqual(filter_alerts(alerts, level="warning"), [alerts[0], alerts[2]])
        self.assertEqual(filter_alerts(alerts, limit=1), [alerts[1]])

    def test_filter_alerts_normalizes_zero_and_negative_limits(self):
        alerts = [{"level": "critical", "metric": "one"}]
        self.assertEqual(filter_alerts(alerts, limit=0), [])
        self.assertEqual(filter_alerts(alerts, limit=-1), [])

    def test_filter_alerts_unknown_level_returns_empty_list(self):
        alerts = [{"level": "warning", "metric": "one"}]
        self.assertEqual(filter_alerts(alerts, level="unknown"), [])

    def test_alert_payload_includes_threshold_and_unit(self):
        alerts = build_operational_alerts({
            "bed_occupancy_rate": 90,
            "total_doctors": 10,
            "doctor_availability_rate": 10,
            "recent_patients_24h": 50,
            "upcoming_appointments_24h": 30,
        })
        metadata = {alert["metric"]: (alert["threshold"], alert["unit"]) for alert in alerts}
        self.assertEqual(metadata, {
            "bed_occupancy_rate": (90.0, "percent"),
            "doctor_availability_rate": (10.0, "percent"),
            "recent_patients_24h": (50, "arrivals"),
            "upcoming_appointments_24h": (30, "appointments"),
        })

    def test_critical_patient_and_appointment_alerts_keep_threshold_metadata(self):
        alerts = build_operational_alerts({
            "recent_patients_24h": 100,
            "upcoming_appointments_24h": 60,
        })
        for alert in alerts:
            self.assertIn("threshold", alert)
            self.assertIn("unit", alert)
        self.assertTrue(all(alert["level"] == "critical" for alert in alerts))
        self.assertEqual(alerts[0]["threshold"], 50 if alerts[0]["metric"] == "recent_patients_24h" else 30)
        self.assertEqual(alerts[1]["threshold"], 30 if alerts[1]["metric"] == "upcoming_appointments_24h" else 50)
        self.assertEqual(alerts[0]["unit"], "arrivals" if alerts[0]["metric"] == "recent_patients_24h" else "appointments")
        self.assertEqual(alerts[1]["unit"], "appointments" if alerts[1]["metric"] == "upcoming_appointments_24h" else "arrivals")

    def test_sort_alerts_prioritizes_critical_before_warning(self):
        alerts = [
            {"level": "warning", "metric": "recent_patients_24h"},
            {"level": "critical", "metric": "bed_occupancy_rate"},
            {"level": "warning", "metric": "doctor_availability_rate"},
        ]
        ordered = sort_alerts(alerts)
        self.assertEqual([alert["metric"] for alert in ordered], [
            "bed_occupancy_rate",
            "doctor_availability_rate",
            "recent_patients_24h",
        ])

    def test_sort_alerts_uses_metric_name_as_tie_breaker(self):
        alerts = [
            {"level": "critical", "metric": "z_metric"},
            {"level": "critical", "metric": "a_metric"},
        ]
        self.assertEqual(
            [alert["metric"] for alert in sort_alerts(alerts)],
            ["a_metric", "z_metric"],
        )

    def test_sort_alerts_ignores_non_dictionary_entries(self):
        alerts = [{"level": "warning", "metric": "patient_volume"}, None, "invalid"]
        self.assertEqual(sort_alerts(alerts), [alerts[0]])

    def test_sort_alerts_handles_unknown_levels_last(self):
        alerts = [
            {"level": "info", "metric": "status"},
            {"level": "warning", "metric": "volume"},
        ]
        self.assertEqual([alert["level"] for alert in sort_alerts(alerts)], ["warning", "info"])

    def test_summarize_alerts_counts_all_severity_levels(self):
        alerts = [
            {"level": "critical", "metric": "bed_occupancy_rate"},
            {"level": "warning", "metric": "recent_patients_24h"},
            {"level": "warning", "metric": "recent_patients_24h"},
        ]
        self.assertEqual(summarize_alerts(alerts), {
            "total": 3,
            "warning": 2,
            "critical": 1,
            "highest_severity": "critical",
            "by_metric": {"bed_occupancy_rate": 1, "recent_patients_24h": 2},
        })

    def test_summarize_alerts_with_unknown_levels_has_no_highest(self):
        summary = summarize_alerts([{"level": "info", "metric": "service_status"}])
        self.assertEqual(summary["highest_severity"], None)
        self.assertEqual(summary["by_metric"], {"service_status": 1})

    def test_summary_prioritizes_critical_and_ignores_missing_metric(self):
        summary = summarize_alerts([
            {"level": "warning", "metric": "bed_occupancy_rate"},
            {"level": "critical", "metric": "bed_occupancy_rate"},
            {"level": "warning"},
        ])
        self.assertEqual(summary["highest_severity"], "critical")
        self.assertEqual(summary["by_metric"], {"bed_occupancy_rate": 2})

    def test_summarize_alerts_empty_input(self):
        self.assertEqual(summarize_alerts([]), {
            "total": 0,
            "warning": 0,
            "critical": 0,
            "highest_severity": None,
            "by_metric": {},
        })

    def test_build_operational_alerts_returns_sorted_output(self):
        alerts = build_operational_alerts({
            "bed_occupancy_rate": 95,
            "recent_patients_24h": 50,
            "upcoming_appointments_24h": 30,
        })
        levels = [alert["level"] for alert in alerts]
        self.assertEqual(levels, ["critical", "warning", "warning"])

    def test_healthy_metrics_return_no_alerts(self):
        metrics = {"bed_occupancy_rate": 89.99, "total_doctors": 10, "doctor_availability_rate": 10.01}
        self.assertEqual(build_operational_alerts(metrics), [])

    def test_occupancy_threshold_is_inclusive(self):
        alerts = build_operational_alerts({"bed_occupancy_rate": 90})
        self.assertEqual([alert["metric"] for alert in alerts], ["bed_occupancy_rate"])
        self.assertEqual(alerts[0]["level"], "critical")

    def test_low_doctor_availability_threshold_is_inclusive(self):
        metrics = {"total_doctors": 10, "doctor_availability_rate": 10}
        alerts = build_operational_alerts(metrics)
        self.assertEqual([alert["metric"] for alert in alerts], ["doctor_availability_rate"])
        self.assertEqual(alerts[0]["level"], "warning")

    def test_both_conditions_return_both_alerts(self):
        metrics = {"bed_occupancy_rate": 95, "total_doctors": 5, "doctor_availability_rate": 0}
        alerts = build_operational_alerts(metrics)
        self.assertEqual(len(alerts), 2)

    def test_high_patient_volume_threshold_is_inclusive(self):
        alerts = build_operational_alerts({"recent_patients_24h": 50})
        self.assertEqual([alert["metric"] for alert in alerts], ["recent_patients_24h"])
        self.assertEqual(alerts[0]["level"], "warning")

    def test_patient_volume_below_threshold_does_not_alert(self):
        alerts = build_operational_alerts({"recent_patients_24h": 49})
        self.assertEqual(alerts, [])

    def test_volume_alert_reports_the_arrival_count(self):
        alert = build_operational_alerts({"recent_patients_24h": 64})[0]
        self.assertEqual(alert["value"], 64)
        self.assertIn("64 arrivals", alert["message"])

    def test_volume_warning_escalates_at_critical_threshold(self):
        warning = build_operational_alerts({"recent_patients_24h": 99})
        critical = build_operational_alerts({"recent_patients_24h": 100})
        self.assertEqual(warning[0]["level"], "warning")
        self.assertEqual(critical[0]["level"], "critical")

    def test_missing_patient_volume_does_not_alert(self):
        self.assertEqual(build_operational_alerts({}), [])

    def test_zero_patient_volume_does_not_alert(self):
        self.assertEqual(build_operational_alerts({"recent_patients_24h": 0}), [])

    def test_negative_patient_volume_does_not_alert(self):
        self.assertEqual(build_operational_alerts({"recent_patients_24h": -1}), [])

    def test_volume_and_occupancy_alerts_can_coexist(self):
        metrics = {"recent_patients_24h": 60, "bed_occupancy_rate": 95}
        alerts = build_operational_alerts(metrics)
        self.assertEqual(len(alerts), 2)
        self.assertEqual({alert["metric"] for alert in alerts}, {
            "recent_patients_24h", "bed_occupancy_rate",
        })

    def test_all_three_operational_alerts_can_coexist(self):
        metrics = {
            "recent_patients_24h": 120, "bed_occupancy_rate": 95,
            "total_doctors": 10, "doctor_availability_rate": 0,
        }
        alerts = build_operational_alerts(metrics)
        self.assertEqual(len(alerts), 3)
        self.assertEqual({alert["level"] for alert in alerts}, {"warning", "critical"})

    def test_upcoming_appointment_threshold_is_inclusive(self):
        alerts = build_operational_alerts({"upcoming_appointments_24h": 30})
        self.assertEqual(alerts[0]["metric"], "upcoming_appointments_24h")
        self.assertEqual(alerts[0]["level"], "warning")

    def test_upcoming_appointment_below_threshold_does_not_alert(self):
        self.assertEqual(build_operational_alerts({"upcoming_appointments_24h": 29}), [])

    def test_upcoming_appointments_remain_warning_below_critical(self):
        alerts = build_operational_alerts({"upcoming_appointments_24h": 59})
        self.assertEqual(alerts[0]["level"], "warning")

    def test_appointment_alert_escalates_to_critical(self):
        alerts = build_operational_alerts({"upcoming_appointments_24h": 60})
        self.assertEqual(alerts[0]["level"], "critical")
        self.assertEqual(alerts[0]["value"], 60)

    def test_zero_or_missing_appointments_do_not_alert(self):
        self.assertEqual(build_operational_alerts({"upcoming_appointments_24h": 0}), [])
        self.assertEqual(build_operational_alerts({}), [])

    def test_appointment_alert_includes_current_count(self):
        alert = build_operational_alerts({"upcoming_appointments_24h": 35})[0]
        self.assertIn("35 appointments", alert["message"])

    def test_appointment_and_patient_volume_alerts_coexist(self):
        metrics = {"upcoming_appointments_24h": 30, "recent_patients_24h": 50}
        alerts = build_operational_alerts(metrics)
        self.assertEqual({alert["metric"] for alert in alerts}, {
            "upcoming_appointments_24h", "recent_patients_24h",
        })


if __name__ == "__main__":
    unittest.main()