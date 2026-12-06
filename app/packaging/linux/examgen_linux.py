"""Linux entry point for the packaged desktop app (AppImage / .deb).

Sets up the Qt WebEngine backend of pywebview, then runs the shared launcher in examgen.desktop.

Graphics: before opening the window, a child process checks that Qt can create an OpenGL
context with the host's drivers. If it cannot (no usable EGL/GLX, broken or missing driver,
virtual machine, ...), the window is drawn in software instead of staying blank.
Override with EXAMGEN_RENDER=software (always software) or EXAMGEN_RENDER=gpu (skip the check),
or the command-line flag --software.
"""
import os
import subprocess
import sys

PROBE_ENV = "EXAMGEN_GL_PROBE"


def _gl_probe() -> int:
    """Child process: exit 0 if Qt can create and use an OpenGL context on this display."""
    from PyQt6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext

    app = QGuiApplication(sys.argv[:1])  # noqa: F841  (must stay alive)
    ctx = QOpenGLContext()
    if not ctx.create():
        return 1
    surface = QOffscreenSurface()
    surface.setFormat(ctx.format())
    surface.create()
    if not surface.isValid() or not ctx.makeCurrent(surface):
        return 2
    ctx.doneCurrent()
    return 0


def _gpu_works() -> bool:
    cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(__file__)]
    env = dict(os.environ, **{PROBE_ENV: "1"})
    try:
        r = subprocess.run(cmd, env=env, timeout=20, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def _add_chromium_flags(*flags: str) -> None:
    current = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split()
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(current + [f for f in flags if f not in current])


def _use_software_rendering() -> None:
    # Qt Quick (which hosts the web view) draws with its CPU renderer, and Chromium skips the GPU.
    os.environ["QT_QUICK_BACKEND"] = "software"
    os.environ["LIBGL_ALWAYS_SOFTWARE"] = "1"
    _add_chromium_flags("--disable-gpu", "--disable-gpu-compositing")


def setup_environment(argv: list) -> None:
    os.environ.setdefault("PYWEBVIEW_GUI", "qt")
    os.environ.setdefault("QT_API", "pyqt6")
    # Chromium's sandbox needs unprivileged user namespaces, which several distributions
    # (Ubuntu 24.04+, some Debian setups) block for apps outside /usr. The window only shows
    # the local app served on 127.0.0.1, so running it without that sandbox is safe.
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    if os.geteuid() == 0:
        _add_chromium_flags("--no-sandbox")

    mode = os.environ.get("EXAMGEN_RENDER", "auto").strip().lower()
    if "--software" in argv:
        argv.remove("--software")
        mode = "software"
    if mode == "software":
        _use_software_rendering()
    elif mode != "gpu" and not _gpu_works():
        print("ExamGen: OpenGL unavailable on this display, using software rendering "
              "(EXAMGEN_RENDER=gpu to force the GPU).", file=sys.stderr)
        _use_software_rendering()


if __name__ == "__main__":
    if os.environ.get(PROBE_ENV) == "1":
        sys.exit(_gl_probe())
    setup_environment(sys.argv)
    from examgen.desktop import main

    sys.exit(main())
