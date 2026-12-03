English | [简体中文](architecture.zh-CN.md)

This document describes the architecture of the LiteArm identification GUI
for contributors and reviewers.

# Architecture

## Context

The app is a PyQt front-end. It does not implement the identification
algorithm; it orchestrates the bundled `litearm-cpp` command-line tools and
presents their results. The firmware device is the authority for motion and
safety.

## Components

| Component | Responsibility | Depends on |
|---|---|---|
| `litearm_ident_gui/app.py` | QApplication, theme, default font | PyQt |
| `litearm_ident_gui/main_window.py` | State machine, start/stop, export | panels, runner, config |
| `litearm_ident_gui/panels.py` | Widget construction | PyQt |
| `litearm_ident_gui/config.py` | Settings persistence, tool discovery | stdlib |
| `litearm_ident_gui/device.py` | Port enumeration, firmware parsing | pyserial |
| `litearm_ident_gui/commands.py` | `10_identify` argument construction | stdlib |
| `litearm_ident_gui/runner.py` | QProcess workers: probe, reset/enable, build, identify | PyQt |
| `litearm_ident_gui/output.py` | SN YAML lookup, validation, export | stdlib |
| `sdk/litearm-cpp` | C++ SDK and CLI tools | Eigen for identification |
| `scripts/` | SDK/Qt runtime build helpers | CMake, Zig, apt-get |

## Data flow

1. The user selects a serial port and the app runs
   `litearm-cpp --port <PORT> fw` to validate the firmware.
2. On start, the app runs `reset`, then `enable`, then
   `10_identify --go --cycles N`.
3. The SDK captures measured `q/dq/tau`, solves the fixed-inertia
   friction/armature block, and writes `SN_<timestamp>.yaml` plus
   `fourier_log.csv`.
4. The app copies the YAML to the user-chosen path, using a non-colliding name
   for automatic exports.
5. The GUI reads process output through QProcess and maps it to run states.

## Boundaries

- The GUI owns orchestration, settings, and file export.
- The SDK owns protocol, capture, and identification.
- Firmware writes are out of scope; the app never calls `--write-model`.
- The bundled `sdk/third_party/eigen3` is a build dependency, not app code.

## Decisions

- Use platform default fonts; do not bundle a specific CJK font.
- Reset before enable so the firmware starts from a clean state.
- Full-inertia identification is enabled by default with four rounds per
  segment; clearing it uses the fixed-inertia friction/armature solve.
- Windows defaults: 100 Hz, 0.05 s deadline tolerance, high-resolution timer.
  Linux defaults: 300 Hz, 0.02 s.
- Prefer direct USB over WSL USB/IP for real-time MIT streaming.
- Keep auto-detected tool paths relative; only explicit choices are persisted.
