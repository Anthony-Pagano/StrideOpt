import threading

from api.jobs import READ_GRACE_S, JobStore


def make(tmp_path):
    return JobStore(tmp_path / "sub" / "jobs.sqlite3")


def test_lifecycle(tmp_path):
    s = make(tmp_path)
    jid = s.create('{"a": 1}', now=1.0)
    row = s.get(jid)
    assert row.status == "queued" and row.progress == 0
    assert row.profile_json == '{"a": 1}' and row.created_at == 1.0
    assert s.start(jid, now=2.0) is True
    row = s.get(jid)
    assert row.status == "running" and row.started_at == 2.0
    s.set_progress(jid, 0.5)
    assert s.get(jid).progress == 0.5
    assert s.finish_done(jid, '{"r": 1}', now=3.0) is True
    row = s.get(jid)
    assert row.status == "done" and row.progress == 1.0
    assert row.result_json == '{"r": 1}' and row.finished_at == 3.0


def test_start_only_from_queued(tmp_path):
    s = make(tmp_path)
    jid = s.create("{}", now=1.0)
    assert s.finish_failed(jid, "boom", now=2.0) is True
    assert s.start(jid, now=3.0) is False
    assert s.get(jid).status == "failed"


def test_finishing_writes_do_not_overwrite_a_failed_job(tmp_path):
    s = make(tmp_path)
    jid = s.create("{}", now=1.0)
    s.start(jid, now=2.0)
    s.set_progress(jid, 0.3)
    assert s.fail_unfinished("server restarted", now=3.0) == 1
    assert s.finish_done(jid, "{}", now=4.0) is False
    s.set_progress(jid, 0.9)
    row = s.get(jid)
    assert row.progress == 0.3
    assert row.status == "failed" and row.error == "server restarted"


def test_fail_unfinished_counts(tmp_path):
    s = make(tmp_path)
    q = s.create("{}", now=1.0)
    r = s.create("{}", now=1.0)
    d = s.create("{}", now=1.0)
    s.start(r, now=2.0)
    s.start(d, now=2.0)
    s.finish_done(d, "{}", now=3.0)
    assert s.fail_unfinished("x", now=4.0) == 2
    assert s.get(q).status == "failed" and s.get(r).status == "failed"
    assert s.get(d).status == "done" and s.get(d).error is None


def test_fail_if_overdue(tmp_path):
    s = make(tmp_path)
    jid = s.create("{}", now=50.0)
    s.start(jid, now=100.0)
    limit = 600.0
    assert s.fail_if_overdue(jid, 100.0 + limit, limit, "timed out") is False
    assert s.fail_if_overdue(jid, 100.0 + limit + 1, limit, "timed out") is True
    row = s.get(jid)
    assert row.status == "failed" and row.error == "timed out"


def test_finish_done_needs_a_running_job(tmp_path):
    s = make(tmp_path)
    jid = s.create("{}", now=1.0)
    before = s.get(jid)
    assert s.finish_done(jid, '{"r": 1}', now=2.0) is False
    assert s.get(jid) == before


def test_finish_failed_leaves_a_done_job_alone(tmp_path):
    s = make(tmp_path)
    jid = s.create("{}", now=1.0)
    s.start(jid, now=2.0)
    assert s.finish_done(jid, '{"r": 1}', now=3.0) is True
    before = s.get(jid)
    assert s.finish_failed(jid, "boom", now=4.0) is False
    assert s.get(jid) == before


def test_fail_if_overdue_ignores_a_job_that_never_started(tmp_path):
    s = make(tmp_path)
    jid = s.create("{}", now=1.0)
    before = s.get(jid)
    assert s.fail_if_overdue(jid, 10_000.0, 600.0, "timed out") is False
    assert s.get(jid) == before


def test_get_unknown_is_none(tmp_path):
    assert make(tmp_path).get("nope") is None


def test_persists_across_instances(tmp_path):
    s = make(tmp_path)
    jid = s.create("{}", now=1.0)
    assert make(tmp_path).get(jid).status == "queued"


def test_concurrent_writer_and_reader(tmp_path):
    a = make(tmp_path)
    b = make(tmp_path)
    jid = a.create("{}", now=1.0)
    a.start(jid, now=2.0)
    errors = []

    def write():
        try:
            for i in range(200):
                b.set_progress(jid, i / 200)
        except Exception as e:  # pragma: no cover
            errors.append(e)

    t = threading.Thread(target=write)
    t.start()
    for _ in range(200):
        assert a.get(jid) is not None
    t.join()
    assert not errors


def test_read_grace_constant():
    assert READ_GRACE_S == 30.0
