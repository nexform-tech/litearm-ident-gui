English | [简体中文](setup.zh-CN.md)

This guide installs and verifies the LiteArm dynamics identification GUI.

# Setup

## Prerequisites

- Python 3.9 or newer.
- PyQt6 and pyserial (installed from `requirements.txt`).
- CMake plus a C++ compiler for the bundled SDK:
  - Windows: Visual Studio Build Tools (MSVC);
  - Linux/WSL: `g++`/`clang++` and `make`/`ninja`, or the Zig fallback below.

## 1. Install dependencies

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

On Windows use `.venv\Scripts\python` instead of `.venv/bin/python`.

## 2. Build

### Python app

No build step is required. Run `./run.sh` (Linux/WSL) or `run.bat` (Windows).

### C++ SDK tools

```bash
# Linux/WSL; the Zig fallback avoids a system toolchain:
.venv/bin/python -m pip install ziglang cmake ninja
.venv/bin/python scripts/build_sdk.py

# Windows (CMake + Visual Studio Build Tools):
.venv\Scripts\python scripts\build_sdk.py
```

Products: `sdk/litearm-cpp/build/10_identify` and `litearm-cpp`, or
`build/Release/*.exe` with a multi-config generator.

## 3. Verify

```bash
.venv/bin/python -m pip install -e ".[test]"
QT_QPA_PLATFORM=offscreen .venv/bin/pytest
# or:
./run_tests.sh
```

Expected result: all tests pass; GUI tests skip when Qt cannot load in a
headless environment. Start the app with `./run.sh`; the window should open and
the tool status should find `10_identify` and `litearm-cpp`.

## Serial access

- Windows: select `COMx`; the picker shows the device name.
- Linux: the user must be in the `dialout` group, or the device node must be
  readable. WSL normally needs `usbipd` to expose `/dev/ttyACM*`.
- WSL USB/IP adds latency; use native Linux or Windows direct USB for real-time
  identification.

## Troubleshooting

**No 10_identify found**

Run `scripts/build_sdk.py`, or choose the correct build directory in the GUI.

**Permission denied on /dev/ttyACM0**

Add the user to `dialout` and re-login, or grant access to the device node.

**Send loop is too late**

Windows builds default to 100 Hz and a 0.05 s deadline tolerance and enable a
high-resolution timer. Linux direct USB uses 300 Hz/0.02 s. WSL USB/IP may still
exceed the deadline; use direct USB.
