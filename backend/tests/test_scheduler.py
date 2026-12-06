from datetime import datetime, timedelta

import pytest

import celery_worker
import models

NOW = datetime(2026, 1, 1, 12, 0)


@pytest.fixture
def queued(monkeypatch, session_factory):
    monkeypatch.setattr(celery_worker, "SessionLocal", session_factory)
    calls = []
    monkeypatch.setattr(
        celery_worker.execute_validation_rule, "delay", lambda *args: calls.append(args)
    )
    return calls


def add_rule(session_factory, **overrides) -> int:
    values = {
        "name": "Brakujące e-maile",
        "rule_type": models.RuleType.BUILT_IN,
        "check_type": models.CheckType.NULL_CHECK,
        "dimension": models.QualityDimension.COMPLETENESS,
        "target_table": "dq_source.customers",
        "target_column": "email",
        "interval_minutes": 10,
        "next_run_at": models.utc_now() - timedelta(seconds=1),
    }
    values.update(overrides)
    with session_factory() as db:
        connection = models.DatabaseConnection(name="źródło", connection_uri_encrypted="x")
        rule = models.ValidationRule(database=connection, **values)
        db.add(rule)
        db.commit()
        return rule.id


def next_run_at(session_factory, rule_id: int) -> datetime | None:
    with session_factory() as db:
        return db.get(models.ValidationRule, rule_id).next_run_at


def test_beat_runs_dispatcher_every_minute():
    entry = celery_worker.celery_app.conf.beat_schedule["dispatch-scheduled-rules"]

    assert entry == {"task": "dispatch_scheduled_rules", "schedule": 60.0}


def test_due_rule_is_queued_as_scheduled_and_rescheduled(queued, session_factory):
    due_at = models.utc_now() - timedelta(seconds=1)
    rule_id = add_rule(session_factory, next_run_at=due_at)

    assert celery_worker.dispatch_scheduled_rules.run() == [rule_id]

    assert queued == [(rule_id, models.ExecutionTrigger.SCHEDULED.value)]
    assert next_run_at(session_factory, rule_id) == due_at + timedelta(minutes=10)


def test_rule_without_next_run_is_due(queued, session_factory):
    rule_id = add_rule(session_factory, next_run_at=None)

    celery_worker.dispatch_scheduled_rules.run()

    assert queued == [(rule_id, models.ExecutionTrigger.SCHEDULED.value)]
    assert next_run_at(session_factory, rule_id) > models.utc_now()


@pytest.mark.parametrize(
    "overrides",
    [
        {"next_run_at": models.utc_now() + timedelta(hours=1)},
        {"is_active": False},
        {"interval_minutes": None},
    ],
    ids=["not-due", "inactive", "manual-only"],
)
def test_rules_that_are_not_due_are_skipped(queued, session_factory, overrides):
    rule_id = add_rule(session_factory, **overrides)
    before = next_run_at(session_factory, rule_id)

    assert celery_worker.dispatch_scheduled_rules.run() == []

    assert queued == []
    assert next_run_at(session_factory, rule_id) == before


def test_rule_due_just_after_the_tick_is_queued_now(queued, session_factory):
    rule_id = add_rule(session_factory, next_run_at=models.utc_now() + timedelta(seconds=10))

    assert celery_worker.dispatch_scheduled_rules.run() == [rule_id]


def test_rule_due_after_the_tolerance_waits(queued, session_factory):
    add_rule(session_factory, next_run_at=models.utc_now() + timedelta(minutes=2))

    assert celery_worker.dispatch_scheduled_rules.run() == []


def test_second_dispatch_does_not_queue_the_rule_again(queued, session_factory):
    add_rule(session_factory)

    celery_worker.dispatch_scheduled_rules.run()
    celery_worker.dispatch_scheduled_rules.run()

    assert len(queued) == 1


def test_next_run_keeps_cadence_when_on_time():
    previous = NOW - timedelta(seconds=30)

    assert celery_worker.next_run_after(previous, 10, NOW) == previous + timedelta(minutes=10)


def test_next_run_skips_runs_missed_during_downtime():
    previous = NOW - timedelta(hours=3)

    assert celery_worker.next_run_after(previous, 10, NOW) == NOW + timedelta(minutes=10)


def test_next_run_starts_from_now_without_previous_run():
    assert celery_worker.next_run_after(None, 5, NOW) == NOW + timedelta(minutes=5)
