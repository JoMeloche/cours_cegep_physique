# PyInstaller spec for the Linux desktop app.  Run from app/:  pyinstaller packaging/linux/examgen-linux.spec
# Produces dist/ExamGen/ExamGen ; build_linux.sh then adds tinytex/ and seed/ next to it and wraps it
# into an AppImage and a .deb.
import os
import re
from PyInstaller.utils.hooks import collect_submodules

app_dir = os.path.join(SPECPATH, "..", "..")
backend = os.path.join(app_dir, "backend")
hidden = collect_submodules("uvicorn") + collect_submodules("webview.platforms") + [
    "examgen.api", "examgen.desktop", "sympy", "multipart", "webview", "qtpy",
    "PyQt6.QtWebEngineWidgets", "PyQt6.QtWebEngineCore", "PyQt6.QtWebChannel", "PyQt6.QtNetwork",
]
datas = [
    (os.path.join(backend, "examgen", "templates"), os.path.join("examgen", "templates")),
    (os.path.join(backend, "examgen", "static"), os.path.join("examgen", "static")),
    (os.path.join(backend, "examgen", "phone"), os.path.join("examgen", "phone")),
    (os.path.join(backend, "examgen", "data"), os.path.join("examgen", "data")),
]

a = Analysis([os.path.join(SPECPATH, "examgen_linux.py")], pathex=[backend], hiddenimports=hidden, datas=datas,
             excludes=["tkinter", "matplotlib", "numpy", "scipy", "pandas", "IPython", "pytest",
                       "gi", "PyQt5", "PySide2", "PySide6", "PyQt6.QtQuick3D", "PyQt6.Qt3DCore",
                       "PyQt6.QtMultimedia", "PyQt6.QtBluetooth", "PyQt6.QtSensors", "PyQt6.QtSerialPort"])

# Libraries that must come from the host, not from the build machine (Ubuntu 22.04).
# The host's GPU drivers (Mesa: libEGL_mesa, iris/radeonsi, iHD VA-API, ...) are loaded into
# this process and need the host's C++ runtime, libgbm and X/xcb stack. A bundled, older copy
# shadows the host one and the driver fails to load (e.g. "CXXABI_1.3.15 not found" on Fedora),
# so Qt gets no EGL and the window stays blank. All of these are ABI-stable and present on any
# Linux desktop, and the host versions are always at least as new as Ubuntu 22.04's.
HOST_LIBS = re.compile(r"^(libstdc\+\+|libgcc_s|libgbm|libva(-drm|-x11|-wayland)?|libvdpau|"
                       r"libxcb(-[a-z0-9-]+)?|libX11(-xcb)?|libexpat|libz|libzstd|libelf|libLLVM.*)\.so(\..*)?$")
# Pillow's own copy (libxcb-9065bb12.so.1.1.0) stays: its core module is linked to that very name, which no host library
# or driver ever asks for, so it cannot shadow the host's libxcb.so.1.
WHEEL_LIB = re.compile(r"-[0-9a-f]{8}\.so(\..*)?$")
a.binaries = [b for b in a.binaries
              if not HOST_LIBS.match(os.path.basename(b[0])) or WHEEL_LIB.search(os.path.basename(b[0]))]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ExamGen", console=False, strip=False)
coll = COLLECT(exe, a.binaries, a.datas, name="ExamGen")
