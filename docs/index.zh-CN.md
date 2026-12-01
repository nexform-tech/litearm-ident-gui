[English](index.md) | 简体中文

本目录面向操作者和贡献者，记录 LiteArm 动力学辨识上位机的安装与架构。

# 文档

## 从这里开始

- [安装](setup.zh-CN.md)：安装依赖、构建 SDK 工具并验证上位机。
- [架构](architecture.zh-CN.md)：模块、数据流和边界。

## 常用任务

- 运行辨识：见 [README](../README.zh-CN.md) 的使用流程。
- 构建内置 C++ SDK：`python scripts/build_sdk.py`。
- 运行离线测试：`pytest` 或 `./run_tests.sh`。

## 参考

- [README](../README.zh-CN.md)：功能、快速开始和安全说明。
- [litearm-cpp SDK](../sdk/litearm-cpp/README.md)：底层 CLI 与辨识文档。
