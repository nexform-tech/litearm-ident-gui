[English](README.md) | 简体中文

LiteArm 动力学辨识上位机是面向 LiteArm 7 轴机械臂的 PyQt 桌面工具，
通过 litearm-cpp 工具链完成动力学辨识。

# LiteArm 动力学辨识上位机

LiteArm 7 轴机械臂的 PyQt 桌面前端，封装
[`litearm-cpp`](https://github.com/nexform-tech/litearm-cpp) 的 `10_identify`
命令行工具：选择串口、校验 litearm-stm32 固件、执行傅里叶激励辨识，并导出
控制器 SN 格式 YAML。

## 功能

- 串口下拉框直接显示接入设备名称（如 `USB 串行设备 (COM22)`），并自动选中
  VID:PID 为 `1d50:606f` 的 LiteArm CDC 端口。
- 通过 `litearm-cpp --port <PORT> fw` 做固件握手和 7 轴校验。
- 每段辨识轮次默认 4 轮，最少 3 轮。
- 默认启用完整惯量辨识（`--full-inertia`）；取消勾选则使用固定惯量，
  只解摩擦/电枢。
- 点击开始后按 reset → enable → `10_identify --go` 执行。
- 可选 `--home-first`，用于折叠/顶着限位的机械臂。
- 辨识结果自动导出为 SN YAML，指定路径时不会静默覆盖旧结果。
- 状态清晰：空闲、检测中、复位中、使能中、辨识中、完成、失败、已取消。
- Windows 与 Linux（含 WSLg）均可运行；使用平台默认 UI 字体，中文由系统字体回退。
- 不写固件、不调用 `--write-model`，只导出 YAML。

## 目录结构

```text
litearm-ident-gui/
├── main.py                  # 启动入口
├── litearm_ident_gui/       # Python 包（Qt UI、runner、配置、串口）
├── sdk/litearm-cpp/         # 内置 Apache-2.0 C++ SDK 源码
├── sdk/third_party/eigen3/  # 构建 SDK 用的 Eigen 头文件
├── scripts/                 # build_sdk.py、Qt 运行库和 Zig 包装器
├── tests/                   # 离线单元、GUI 冒烟和假工具测试
├── docs/                    # 安装与架构文档
├── run.sh / run.bat         # Linux/WSL 与 Windows 启动脚本
├── qt_env.sh                # 本地 Qt 运行库环境
└── requirements.txt
```

## 快速开始

### Linux / WSL

```bash
git clone https://github.com/nexform-tech/litearm-ident-gui.git
cd litearm-ident-gui
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./run.sh
```

精简 Debian/WSL 缺 Qt 运行库时，可用免 root 脚本：

```bash
bash scripts/build_qt_runtime.sh   # 生成 ./.qt-runtime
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

### 构建 C++ 工具

上位机调用 `sdk/litearm-cpp` 构建出的 `10_identify` 和 `litearm-cpp`。

- **Windows**：CMake + Visual Studio Build Tools（MSVC）。
- **Linux/WSL**：CMake + C++ 编译器，或使用文件夹内 Zig 回退
  （`pip install ziglang cmake ninja`）。

```bash
.venv/bin/python scripts/build_sdk.py        # Linux/WSL
.venv\Scripts\python scripts\build_sdk.py    # Windows
```

产物在 `sdk/litearm-cpp/build/`（多配置生成器为 `build/Release/`），上位机会
自动发现。

## 使用流程

1. 在串口下拉框选择接入设备。
2. 点“检测设备”，等待显示 `Litearm…-7J`。
3. 设置每段辨识轮次（默认 4，最少 3），确认“完整惯量辨识”开关。
4. 可选：选择 SN 模板、输出 YAML 路径、勾选“开始前回零”。
5. 点“开始辨识”，确认安全提示。
6. 上位机复位、使能机械臂，运行 `10_identify --go`，并导出 YAML。

## 测试

```bash
.venv/bin/python -m pip install -e ".[test]"
.venv/bin/pytest
# 或：
./run_tests.sh
```

测试覆盖配置、串口/设备解析、SN 模板校验、YAML 导出、QProcess 路径、GUI
冒烟，以及假工具端到端流程。无显示环境时 GUI 测试自动跳过。

## 安全

辨识期间机械臂会运动。请保持工作区清空、托住机械臂并确保急停可用。`reset`
可能短暂失去保持力矩。程序不会写固件 Flash。

## 实时传输

原生 Linux 直连 USB 和 Windows 直连 USB 延迟最低。WSL 通过 usbipd 的 USB/IP
会引入延迟，可能触发 SDK 的发送截止时间保护；真机实时辨识建议使用原生
Linux 或 Windows 直连。

## 文档

- [安装](docs/setup.zh-CN.md)
- [架构](docs/architecture.zh-CN.md)

## 许可证

Apache-2.0，见 [LICENSE](LICENSE)。内置 `litearm-cpp` SDK 为 Apache-2.0；
Eigen 为 MPL-2.0/BSD，各自目录中附有许可证。
