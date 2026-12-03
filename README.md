English | [简体中文](README.zh-CN.md)

LiteArm Dynamics Identification GUI is a PyQt desktop front-end for
identifying the dynamics of the LiteArm 7-DoF arm through the litearm-cpp
toolchain.

# LiteArm Dynamics Identification GUI

A PyQt desktop front-end for the LiteArm 7-DoF arm. It wraps the
[`litearm-cpp`](https://github.com/nexform-tech/litearm-cpp) `10_identify`
command-line tool: choose a serial port, verify the litearm-stm32 firmware,
run a Fourier-excitation identification, and export the controller SN YAML.

## Features

- Serial-port picker that shows the connected device name (for example
  `USB Serial Device (COM22)`) and auto-selects the LiteArm CDC port
  (VID:PID `1d50:606f`).
- Firmware handshake and 7-joint validation through
  `litearm-cpp --port <PORT> fw`.
- Configurable identification rounds per excitation segment (default 4,
  minimum 3).
- Full-inertia identification (`--full-inertia`) is enabled by default; clear
  the option to solve only friction/armature with the fixed-inertia bank.
- Start sequence: reset, enable, then `10_identify --go`.
- Optional `--home-first` for arms folded against their limits.
- Automatic SN YAML export to a chosen path without silently overwriting
  earlier results.
- Clear run state: idle, probing, resetting, enabling, identifying, done,
  failed, cancelled.
- Windows and Linux (including WSLg) support. Uses the platform default UI
  font; CJK glyphs fall back through the system font configuration.
- No firmware writes: the app only exports YAML.

## Repository layout

```text
litearm-ident-gui/
├── main.py                  # launcher
├── litearm_ident_gui/       # Python package (Qt UI, runner, config, device)
├── sdk/litearm-cpp/         # bundled Apache-2.0 C++ SDK source
├── sdk/third_party/eigen3/  # bundled Eigen headers for the SDK build
├── scripts/                 # build_sdk.py, Qt runtime and Zig wrappers
├── tests/                   # offline unit, GUI smoke, and fake-tool tests
├── docs/                    # setup and architecture guides
├── run.sh / run.bat         # Linux/WSL and Windows launchers
├── qt_env.sh                # local Qt runtime environment
└── requirements.txt
```

## Quick start

### Linux / WSL

```bash
git clone https://github.com/nexform-tech/litearm-ident-gui.git
cd litearm-ident-gui
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./run.sh
```

Minimal Debian/WSL images can lack Qt's shared libraries. The repository
includes a no-root helper:

```bash
bash scripts/build_qt_runtime.sh   # creates ./.qt-runtime
./run.sh
```

### Windows

```bat
git clone https://github.com/nexform-tech/litearm-ident-gui.git
cd litearm-ident-gui
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
run.bat
```

### Build the C++ tools

The app calls two executables produced from `sdk/litearm-cpp`:
`10_identify` and `litearm-cpp`.

- **Windows**: CMake plus Visual Studio Build Tools (MSVC).
- **Linux/WSL**: CMake and a C++ compiler, or the folder-local Zig fallback
  (`pip install ziglang cmake ninja`).

```bash
.venv/bin/python scripts/build_sdk.py        # Linux/WSL
.venv\Scripts\python scripts\build_sdk.py    # Windows
```

Products appear in `sdk/litearm-cpp/build/` (or `build/Release/` with a
multi-config generator). The GUI auto-detects them.

## Usage

1. Select the connected device in the serial picker.
2. Click **检测设备 / Detect device**; wait for `Litearm…-7J`.
3. Set rounds (default 4, minimum 3) and keep or clear **full inertia**.
4. Optionally choose an SN template, output YAML path, and **home first**.
5. Click **开始辨识 / Start identification** and confirm the safety prompt.
6. The app resets and enables the arm, runs `10_identify --go`, and exports the
   YAML result.

## Tests

```bash
.venv/bin/python -m pip install -e ".[test]"
.venv/bin/pytest
# or:
./run_tests.sh
```

The suite covers configuration, serial/device parsing, SN-template validation,
YAML export, QProcess paths, GUI smoke tests, and a fake-tool end-to-end flow.
GUI tests run offscreen and skip automatically when Qt cannot load.

## Safety

The arm moves during identification. Keep the workspace clear, support the arm,
and keep the emergency stop within reach. `reset` can briefly drop the holding
torque. The app never calls `--write-model` or writes firmware flash.

## Real-time transport

Native Linux direct USB and Windows direct USB give the lowest latency. WSL
with `usbipd` exposes `/dev/ttyACM*` through USB/IP, which adds latency and can
trigger the SDK's send-deadline guard during high-rate MIT streaming; use
native Linux or Windows direct USB for real-time identification.

## Documentation

- [Setup](docs/setup.md)
- [Architecture](docs/architecture.md)

## License

Apache-2.0. See [LICENSE](LICENSE). The bundled `litearm-cpp` SDK is
Apache-2.0; Eigen is MPL-2.0/BSD. See the third-party notices in those
directories.
