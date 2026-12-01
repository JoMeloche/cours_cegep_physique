"""The « new version » check: version comparison, caching, and silence when offline."""
import urllib.error

from examgen import __version__, update_check as UC


def _reset():
    UC._cache.update(at=0.0, ttl=0.0, latest=None)


def test_compare_versions():
    assert UC.is_newer("v2.2.0", "2.1.3")
    assert UC.is_newer("2.10", "2.9.9")
    assert not UC.is_newer("2.1.3", "2.1.3")
    assert not UC.is_newer("v2.1", "2.1.0")
    assert not UC.is_newer("2.1.2", "2.1.3")
    assert not UC.is_newer("2.2.0-beta", "2.1.3")
    assert not UC.is_newer("", "2.1.3")


def test_newer_release_is_reported_and_cached(monkeypatch):
    _reset()
    calls = []

    def fake():
        calls.append(1)
        return {"version": "99.0.0", "url": "https://github.com/x", "published_at": None, "name": ""}
    monkeypatch.setattr(UC, "_fetch", fake)
    monkeypatch.delenv("EXAMGEN_NO_UPDATE_CHECK", raising=False)
    r = UC.check()
    assert r["current"] == __version__ and r["update"]["version"] == "99.0.0"
    UC.check()
    assert len(calls) == 1  # second call served from the cache


def test_same_version_and_offline_are_quiet(monkeypatch):
    _reset()
    monkeypatch.setattr(UC, "_fetch", lambda: {"version": __version__, "url": "", "published_at": None, "name": ""})
    assert UC.check()["update"] is None
    _reset()

    def offline():
        raise urllib.error.URLError("no network")
    monkeypatch.setattr(UC, "_fetch", offline)
    assert UC.check()["update"] is None


def test_opt_out(monkeypatch):
    _reset()
    monkeypatch.setattr(UC, "_fetch", lambda: (_ for _ in ()).throw(AssertionError("should not call GitHub")))
    monkeypatch.setenv("EXAMGEN_NO_UPDATE_CHECK", "1")
    assert UC.check() == {"current": __version__, "update": None}
