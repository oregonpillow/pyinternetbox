"""The example alerting rules in prometheus/alerts.yml. promtool checks what they do: see prometheus/alerts.test.yml."""

from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
RULES = (ROOT / "prometheus" / "alerts.yml").read_text(encoding="utf-8")


def test_the_metrics_are_the_exporters() -> None:
    """e.g. after a metric is renamed. Counters are named without "_total" in the code."""
    code = "".join((ROOT / "internetbox_client" / name).read_text(encoding="utf-8") for name in ("metrics.py", "exporter.py"))
    metrics = set(re.findall(r"\binternetbox_[a-z0-9_]+", RULES))
    assert len(metrics) >= 10
    assert sorted(m for m in metrics if f'"{m.removesuffix("_total")}"' not in code) == []


def test_every_alert_is_documented() -> None:
    docs = (ROOT / "docs" / "exporter.md").read_text(encoding="utf-8")
    alerts = re.findall(r"^\s+- alert: (\w+)$", RULES, re.MULTILINE)
    assert len(alerts) == len(set(alerts)) >= 10
    assert [alert for alert in alerts if f"`{alert}`" not in docs] == []
