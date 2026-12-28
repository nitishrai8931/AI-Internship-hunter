from unittest.mock import Mock, patch

from sqlalchemy.exc import OperationalError

from services.api.discovery_ops import alerts, supervise


def test_alert_thresholds():
    assert not alerts({"provider_recent": True, "requests": 29, "backlog": 19})
    assert set(
        alerts(
            {
                "requests": 30,
                "backlog": 20,
                "failed": 1,
                "expired_leases": 1,
                "delay_seconds": 86400,
                "stale": 1,
            }
        )
    ) == {
        "source_unconfirmed",
        "requests",
        "backlog",
        "failed",
        "expired_leases",
        "delay_seconds",
        "stale",
    }


def test_recovery_and_redaction(capsys):
    stop = Mock()
    stop.is_set.side_effect = [False] * 4 + [True]
    failure = OperationalError("private-marker", {}, Exception("private-marker"))
    with (
        patch(
            "services.api.discovery_ops.maintain",
            side_effect=[failure] * 3 + [{"provider_recent": True}],
        ),
        patch("services.api.discovery_ops.tick", return_value=False),
    ):
        supervise(None, stop)
    output = capsys.readouterr().out
    assert "private-marker" not in output
    assert (
        '"repeated": true' in output
        and "heartbeat" in output
        and "worker_stopped" in output
    )
    assert [call.args[0] for call in stop.wait.call_args_list] == [60, 120, 120, 30]
