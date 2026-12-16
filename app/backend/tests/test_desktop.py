"""Windowed desktop builds have no console (sys.stdout/sys.stderr are None)."""
import sys

import uvicorn

from examgen import desktop


def test_no_console_streams_go_to_log_file(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    desktop._ensure_std_streams(tmp_path)
    try:
        # Crashed with "'NoneType' object has no attribute 'isatty'" in the Windows .exe.
        uvicorn.Config(lambda scope, receive, send: None, host="127.0.0.1", port=0, log_level="warning")
        print("hello", file=sys.stderr)
        assert "hello" in (tmp_path / "examgen.log").read_text(encoding="utf-8")
    finally:
        sys.stdout.close()


def test_console_streams_untouched(tmp_path):
    before = (sys.stdout, sys.stderr)
    desktop._ensure_std_streams(tmp_path)
    assert (sys.stdout, sys.stderr) == before
    assert not (tmp_path / "examgen.log").exists()
