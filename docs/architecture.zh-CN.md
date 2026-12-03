[English](architecture.md) | 简体中文

本文面向贡献者和评审，说明 LiteArm 辨识上位机的架构。

# 架构

## 背景

上位机是 PyQt 前端，不实现辨识算法；它编排内置 `litearm-cpp` 命令行工具并展示
结果。机械臂的运动与安全以固件为准。

## 组件

| 组件 | 职责 | 依赖 |
|---|---|---|
| `litearm_ident_gui/app.py` | QApplication、主题、默认字体 | PyQt |
| `litearm_ident_gui/main_window.py` | 状态机、开始/停止、导出 | panels、runner、config |
| `litearm_ident_gui/panels.py` | 界面控件构建 | PyQt |
| `litearm_ident_gui/config.py` | 设置持久化、工具发现 | 标准库 |
| `litearm_ident_gui/device.py` | 串口枚举、固件输出解析 | pyserial |
| `litearm_ident_gui/commands.py` | `10_identify` 参数构造 | 标准库 |
| `litearm_ident_gui/runner.py` | QProcess：握手、复位/使能、构建、辨识 | PyQt |
| `litearm_ident_gui/output.py` | SN YAML 查找、校验、导出 | 标准库 |
| `sdk/litearm-cpp` | C++ SDK 与 CLI 工具 | 辨识部分需要 Eigen |
| `scripts/` | SDK/Qt 运行库构建脚本 | CMake、Zig、apt-get |

## 数据流

1. 选择串口后，上位机调用 `litearm-cpp --port <PORT> fw` 校验固件。
2. 开始后依次执行 `reset` → `enable` → `10_identify --go --cycles N`。
3. SDK 采集 `q/dq/tau`，求解固定惯量下的摩擦/电枢块，写出
   `SN_<时间戳>.yaml` 和 `fourier_log.csv`。
4. 上位机把 YAML 复制到用户指定路径；自动导出遇到重名会追加序号。
5. GUI 通过 QProcess 读取输出并映射为运行状态。

## 边界

- GUI 负责编排、设置和文件导出。
- SDK 负责协议、采集和辨识。
- 不写固件；程序不调用 `--write-model`。
- `sdk/third_party/eigen3` 是构建依赖，不属于应用代码。

## 决策

- 使用平台默认字体，不内置特定中文字体。
- 使能前先 reset，保证固件从干净状态开始。
- 默认启用完整惯量辨识，每段 4 轮；取消后使用固定惯量，只解摩擦/电枢。
- Windows 默认 100 Hz、0.05 s 容差并启用高精度定时器；Linux 默认 300 Hz、0.02 s。
- 实时 MIT 流优先直连 USB，不建议 WSL USB/IP。
- 自动检测的工具路径不持久化；只有用户显式选择才保存。
