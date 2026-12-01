#!/usr/bin/env python3
"""Configure and build the bundled litearm-cpp SDK tools.

Outputs (relative to this folder):
    sdk/litearm-cpp/build/10_identify
    sdk/litearm-cpp/build/litearm-cpp
    or sdk/litearm-cpp/build/Release/*.exe with a multi-config generator.

Eigen3 headers are bundled under sdk/third_party/eigen3. The script uses the
venv-local cmake/ninja plus either the system g++/clang++ or the folder-local
ziglang compiler wrappers (scripts/zig-*), so a minimal WSL needs no root
toolchain installation.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

APP_DIR = Path(__file__).resolve().parent.parent
SDK_DIR = APP_DIR / "sdk" / "litearm-cpp"
BUILD_DIR = SDK_DIR / "build"
EIGEN_PREFIX = APP_DIR / "sdk" / "third_party" / "eigen3" / "usr"
OUTPUTS = ("10_identify", "litearm-cpp")


def _venv_tool(name: str) -> Optional[Path]:
    candidate = Path(sys.executable).parent / name
    return candidate if candidate.is_file() else None


def find_cmake() -> Optional[str]:
    override = os.environ.get("CMAKE")
    if override:
        return override
    local = _venv_tool("cmake")
    if local is not None:
        return str(local)
    return shutil.which("cmake")


def main() -> int:
    parser = argparse.ArgumentParser(description="构建内置的 litearm-cpp SDK")
    parser.add_argument("--clean", action="store_true", help="先删除 build 目录")
    parser.add_argument(
        "--jobs", type=int, default=os.cpu_count() or 2, help="并行编译任务数"
    )
    args = parser.parse_args()

    if not (SDK_DIR / "CMakeLists.txt").is_file():
        print(f"未找到 SDK 源码：{SDK_DIR}", file=sys.stderr)
        return 2

    cmake = find_cmake()
    if not cmake:
        print(
            "未找到 cmake。请安装 CMake 并加入 PATH，或用 CMAKE=... 指定路径。",
            file=sys.stderr,
        )
        return 2

    env = os.environ.copy()
    venv_bin = Path(sys.executable).parent
    env["PATH"] = str(venv_bin) + os.pathsep + env.get("PATH", "")

    zig_cxx = APP_DIR / "scripts" / "zig-cxx"
    zig_cc = APP_DIR / "scripts" / "zig-cc"
    local_ninja = _venv_tool("ninja") or (
        Path(shutil.which("ninja")) if shutil.which("ninja") else None
    )
    use_zig = (
        os.name != "nt"
        and not env.get("CXX")
        and not any(shutil.which(name) for name in ("g++", "clang++", "c++"))
        and zig_cxx.is_file()
        and zig_cc.is_file()
        and local_ninja is not None
    )
    if use_zig:
        # Folder-local fallback: ziglang provides the C/C++ compiler, and the
        # venv's ninja/cmake provide the build tools (no root install needed).
        env["CC"] = str(zig_cc)
        env["CXX"] = str(zig_cxx)
        env["CMAKE_GENERATOR"] = env.get("CMAKE_GENERATOR", "Ninja")

    if os.name != "nt":
        has_builder = (
            use_zig
            or env.get("CMAKE_GENERATOR")
            or env.get("CMAKE_MAKE_PROGRAM")
            or shutil.which("make")
            or shutil.which("ninja")
        )
        if not has_builder:
            print(
                "未找到 make/ninja。请安装构建工具（例如 build-essential）"
                "并加入 PATH。",
                file=sys.stderr,
            )
            return 2
        if not (
            use_zig
            or env.get("CXX")
            or any(shutil.which(name) for name in ("g++", "clang++", "c++"))
        ):
            print(
                "未找到 C++ 编译器（g++/clang++）。请安装 build-essential，"
                "或用 CXX=... 指定编译器。",
                file=sys.stderr,
            )
            return 2

    if args.clean and BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)

    configure = [
        cmake,
        "-S",
        str(SDK_DIR),
        "-B",
        str(BUILD_DIR),
        "-DLITEARM_BUILD_IDENT=ON",
        "-DLITEARM_BUILD_EXAMPLES=ON",
        "-DLITEARM_BUILD_TESTS=OFF",
    ]
    if EIGEN_PREFIX.is_dir():
        configure.append(f"-DCMAKE_PREFIX_PATH={EIGEN_PREFIX}")
        configure.append(
            f"-DEigen3_DIR={EIGEN_PREFIX / 'share' / 'eigen3' / 'cmake'}"
        )
    # Ignored (with a warning) by multi-config generators such as Visual Studio,
    # but required for single-config generators including Ninja on Windows.
    configure.append("-DCMAKE_BUILD_TYPE=Release")
    if use_zig:
        configure.extend(["-G", env.get("CMAKE_GENERATOR", "Ninja")])
        configure.append(f"-DCMAKE_MAKE_PROGRAM={local_ninja}")
        configure.append(f"-DCMAKE_C_COMPILER={zig_cc}")
        configure.append(f"-DCMAKE_CXX_COMPILER={zig_cxx}")
        configure.append(f"-DCMAKE_AR={APP_DIR / 'scripts' / 'zig-ar'}")
        configure.append(
            f"-DCMAKE_RANLIB={APP_DIR / 'scripts' / 'zig-ranlib'}"
        )
    elif env.get("CMAKE_GENERATOR"):
        configure.extend(["-G", env["CMAKE_GENERATOR"]])

    if os.name == "nt":
        # The SDK sources contain UTF-8 Chinese comments.  Without /utf-8 MSVC
        # interprets them using the local code page, and some byte sequences
        # splice the following line into a comment.  CL appends the flag without
        # overriding CMake's default MSVC flags (/EHsc, /GR, ...).
        env["CL"] = (
            env.get("CL", "")
            + " /utf-8 /D_USE_MATH_DEFINES /DNOMINMAX /DWIN32_LEAN_AND_MEAN"
        ).strip()

    print(
        "只构建目标：10_identify（辨识）与 litearm-cpp（设备握手）",
        flush=True,
    )
    print("$ " + " ".join(configure), flush=True)
    code = subprocess.call(configure, env=env)
    if code != 0:
        print(
            "\n配置失败。常见原因：CMake 未安装/不在 PATH、没有可用的 C++ "
            "编译器或生成器（Windows: Visual Studio Build Tools；"
            "Linux/WSL: build-essential）。",
            file=sys.stderr,
        )
        return code

    build = [
        cmake,
        "--build",
        str(BUILD_DIR),
        "--config",
        "Release",
        "--parallel",
        str(max(1, args.jobs)),
        "--target",
        "10_identify",
        "litearm-cpp",
    ]
    print("$ " + " ".join(build), flush=True)
    code = subprocess.call(build, env=env)
    if code != 0:
        print(
            "\n编译失败。请查看上面的编译器错误；完整日志见本窗口。",
            file=sys.stderr,
        )
        return code

    exe = ".exe" if os.name == "nt" else ""
    candidates = (
        BUILD_DIR,
        BUILD_DIR / "Release",
        BUILD_DIR / "Debug",
        BUILD_DIR / "examples",
    )
    for directory in candidates:
        found = [
            directory / (name + exe)
            for name in OUTPUTS
            if (directory / (name + exe)).is_file()
        ]
        if found:
            print("构建完成：", flush=True)
            for path in found:
                print(f"  {path}", flush=True)
            return 0

    print("构建结束，但未找到 10_identify / litearm-cpp 产物。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
