[English](setup.md) | 简体中文

本指南安装并验证 LiteArm 动力学辨识上位机。

# 安装

## 前置条件

- Python 3.9 或更新版本。
- PyQt6 和 pyserial（由 `requirements.txt` 安装）。
- 构建内置 SDK 需要 CMake 和 C++ 编译器：
  - Windows：Visual Studio Build Tools（MSVC）；
  - Linux/WSL：`g++`/`clang++` 和 `make`/`ninja`，或使用下面的 Zig 回退。

## 1. 安装依赖

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Windows 下把 `.venv/bin/python` 换成 `.venv\Scripts\python`。

## 2. 构建

### Python 上位机

无需构建。Linux/WSL 运行 `./run.sh`，Windows 运行 `run.bat`。

### C++ SDK 工具

```bash
# Linux/WSL；Zig 回退不需要系统工具链：
.venv/bin/python -m pip install ziglang cmake ninja
.venv/bin/python scripts/build_sdk.py

# Windows（CMake + Visual Studio Build Tools）：
.venv\Scripts\python scripts\build_sdk.py
```

产物：`sdk/litearm-cpp/build/10_identify` 和 `litearm-cpp`，多配置生成器为
`build/Release/*.exe`。

## 3. 验证

```bash
.venv/bin/python -m pip install -e ".[test]"
QT_QPA_PLATFORM=offscreen .venv/bin/pytest
# 或：
./run_tests.sh
```

预期：测试全部通过；无显示环境时 GUI 测试自动跳过。运行 `./run.sh` 后窗口应
打开，工具状态应找到 `10_identify` 和 `litearm-cpp`。

## 串口权限

- Windows：选择 `COMx`，下拉框显示设备名称。
- Linux：用户需加入 `dialout` 组，或设备节点可读。
- WSL 通常需要 `usbipd` 才能看到 `/dev/ttyACM*`。

WSL 的 USB/IP 会引入延迟；真机实时辨识建议原生 Linux 或 Windows 直连 USB。

## 故障排查

**找不到 10_identify**

运行 `scripts/build_sdk.py`，或在界面选择正确的 build 目录。

**/dev/ttyACM0 权限不足**

把用户加入 `dialout` 组并重新登录，或授予设备节点权限。

**send loop is too late**

Windows 版默认 100 Hz、0.05 s 容差并启用高精度定时器；Linux 直连默认
300 Hz/0.02 s。WSL USB/IP 仍可能超时，建议直连 USB。
