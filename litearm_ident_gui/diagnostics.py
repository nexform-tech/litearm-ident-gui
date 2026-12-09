"""Translate litearm-cpp failures into actionable Chinese guidance.

The C++ tools report precise but terse conditions, for example
``capture_center: payload mass is non-zero; identification assumes an empty
arm``.  Showing only the last log lines leaves the operator without a next
step, so known conditions are mapped to a short explanation plus numbered
troubleshooting steps.  The original line is kept for reference.

Pure functions only: no Qt imports, unit-tested offline.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional


@dataclass(frozen=True)
class Diagnosis:
    """A human-readable explanation of one tool failure."""

    title: str
    summary: str
    steps: tuple[str, ...]
    raw: str = ""

    def render(self, note: str = "") -> str:
        """Format the diagnosis for a QMessageBox body."""
        blocks = [self.summary.strip(), "", "怎么排查："]
        blocks.extend(f"{index}. {step}" for index, step in enumerate(self.steps, 1))
        if self.raw:
            blocks.extend(["", f"工具原始信息：{self.raw}"])
        if note:
            blocks.extend(["", note])
        return "\n".join(blocks)


# Lines that usually carry the actionable error, used when no specific rule
# matched.  Matched case-insensitively against every log line.
_ERROR_MARKERS = (
    "出错",
    "错误",
    "失败",
    "error",
    "exception",
    "abort",
    "reject",
    "fault",
    "故障",
    "超时",
    "timeout",
    "占用",
    "err [",
)


def _raw_lines(text: str, needles: Iterable[str], limit: int = 3) -> str:
    """Return the most relevant error lines (newest last), never the command."""
    lines = [
        line.strip()
        for line in (text or "").splitlines()
        if line.strip() and not line.lstrip().startswith("$ ")
    ]
    lowered = [line.casefold() for line in lines]
    hits: list[str] = []
    for line, low in zip(lines, lowered):
        if any(needle in low for needle in needles) and line not in hits:
            hits.append(line)
    if not hits:
        hits = [
            line
            for line, low in zip(lines, lowered)
            if any(marker in low for marker in _ERROR_MARKERS)
        ]
    if not hits:
        hits = lines[-limit:]
    return "\n".join(hits[-limit:])


def diagnose_identify_failure(
    log_text: str,
    exit_code: Optional[int] = None,
    message: str = "",
) -> Diagnosis:
    """Explain why ``10_identify`` failed and what to do next."""
    text = log_text or ""
    low = text.casefold()

    if "payload mass is non-zero" in low:
        return Diagnosis(
            title="末端负载参数不为 0，辨识被拒绝",
            summary=(
                "固件里记录着末端负载质量（0x28 item 4）。10_identify 只按“空臂”"
                "建模，读到非零负载会在采样开始前中止，避免把负载的重力算进连杆参数。"
                "这是保护检查，不是程序故障，也不是串口或固件握手问题。"
            ),
            steps=(
                "确认机械臂末端是否真的装了东西（夹爪、相机、支架等）。"
                "空臂辨识前必须先拆掉负载。",
                "如果确实带负载：先拆下做空臂辨识；负载本身用 "
                "11_identify_payload 单独标定，不要清零参数后戴着负载跑——"
                "那样负载会被算进连杆参数。",
                "如果是残留参数：打开 litearm-studio → “控制器参数与标定” → "
                "“末端负载”，把质量和质心 X/Y/Z 全部填 0，点“保存”"
                "（固件会读回生效值）。",
                "需要断电后仍保持 0：在“安装方向”或“增益与限位”页底部点"
                "“固化到 Flash”（需先失能）。",
                "清除后回到本窗口点“检测设备”，状态显示“已识别 litearm-stm32”"
                "后再点“开始辨识”。",
            ),
            raw=_raw_lines(text, ("payload mass is non-zero",), limit=1),
        )

    if "outside the soft limits" in low:
        return Diagnosis(
            title="起始位姿超出关节软限位，未开始采样",
            summary=(
                "机械臂当前姿态不在允许的运动范围内，10_identify 在运动前就中止了，"
                "没有采集任何数据。"
            ),
            steps=(
                "勾选“开始前回零（--home-first）”，让机械臂先回到零位。",
                "或手动把机械臂摆到工作空间中间、远离限位的姿态。",
                "重新点“检测设备”后再开始辨识。",
            ),
            raw=_raw_lines(text, ("outside the soft limits",), limit=1),
        )

    if "host fk does not match firmware tcp" in low:
        return Diagnosis(
            title="主机运动学与固件 TCP 不一致",
            summary=(
                "10_identify 用主机 DH 模型算出的末端位置和固件回报的 TCP 相差超过 "
                "5 mm，说明两边的运动学模型或固件版本不匹配。继续运动会把模型误差"
                "带进采样，所以工具中止。"
            ),
            steps=(
                "确认工具目录里的 10_identify 与固件是配套版本（重新构建或更新工具）。",
                "检查 SN 模板是否来自另一套 DH 模型。",
                "用 litearm-studio 查看当前 TCP，与 DH/litearm_dh.urdf 对比。",
                "不要忽略此错误强行运行。",
            ),
            raw=_raw_lines(text, ("host fk does not match firmware tcp",), limit=1),
        )

    if "joint fault during streaming" in low:
        return Diagnosis(
            title="采样过程中出现关节故障",
            summary=(
                "固件在某个关节报告故障，采样被安全中止；本次不会生成结果 YAML。"
            ),
            steps=(
                "用 litearm-cpp status 或 litearm-studio 的“诊断”页查看 "
                "joint_fault / err 故障码。",
                "排查急停、碰撞、过温、驱动器报警。",
                "处理后先“复位”，再重新“检测设备”。",
                "故障未消失前不要反复开始，以免带故障运动。",
            ),
            raw=_raw_lines(text, ("joint fault during streaming",), limit=1),
        )

    if "did not reach the trajectory start" in low:
        return Diagnosis(
            title="机械臂未到达轨迹起点",
            summary=(
                "使能后 movej 到傅里叶轨迹起点的误差超过 5 cm，工具中止，"
                "没有开始采样。"
            ),
            steps=(
                "检查运动路径是否被遮挡、线缆是否拉紧、是否顶着限位。",
                "勾选“开始前回零”后重试。",
                "如果反复出现：核对本窗口“安装方式”是否与实物一致——"
                "重力补偿方向错误会让机械臂停在偏离目标的位置。",
                "确认使能后机械臂能正常保持位置（先手动小幅移动确认）。",
            ),
            raw=_raw_lines(text, ("did not reach the trajectory start",), limit=1),
        )

    # Both ``movej`` timeouts ("未到位, 超时 …" / "…仍在运动") and the
    # Cartesian variant end with this wording.  In the field this is usually
    # not a controller fault: the selected mount orientation does not match
    # the physical installation, so the firmware gravity vector written by
    # ``10_identify`` pulls the arm away from the target.
    if "未到位" in text or "未到目标位姿" in text:
        return Diagnosis(
            title="运动没有在超时内到位（先核对安装方式/重力设置）",
            summary=(
                "movej/move_p 在超时前没有到达目标：可能是机械臂被重力拉偏"
                "（安装方式与实物不一致，重力补偿方向错误），也可能被限位或"
                "线缆挡住、末端负载参数与实际不符，或驱动力矩不足。"
            ),
            steps=(
                "核对本窗口“安装方式”是否与机械臂实际装向一致"
                "（正装/倒装/侧装 ±X/±Y）。选错时 10_identify 会把错误的"
                "重力向量写进固件（0x28 item 6），运动必然到不了位。",
                "不确定时先用 litearm-studio 的“控制器参数与标定 → 安装方向”"
                "页读当前重力向量，再回本窗口选同一装向。",
                "如果只是被挡住：勾选“开始前回零”，或手动把机械臂移到"
                "工作空间中间、远离限位的位置。",
                "确认末端负载：空臂辨识时负载必须为 0；确实带负载要先拆掉。",
                "仍失败时用 litearm-cpp status 看 dq/err：一直有速度说明在被"
                "重力或外力拉；静止但偏差大说明增益、模型或机械问题。",
            ),
            raw=_raw_lines(text, ("未到位", "未到目标位姿"), limit=2),
        )

    if "no valid samples" in low:
        return Diagnosis(
            title="没有采集到有效数据",
            summary=(
                "采样期间状态流没有有效样本，通常是 USB 链路不稳或固件状态上报异常。"
            ),
            steps=(
                "确认 USB 线连接稳定，串口没有被 litearm-studio 等程序占用。",
                "用 litearm-cpp status 确认状态帧连续。",
                "重新“检测设备”后重试。",
            ),
            raw=_raw_lines(text, ("no valid samples",), limit=1),
        )

    if "requires a 7-joint arm" in low:
        return Diagnosis(
            title="设备不是 7 关节机械臂",
            summary="10_identify 只支持 7J 机械臂，当前设备不满足。",
            steps=(
                "确认连接的是 7J 版本机械臂。",
                "重新“检测设备”，确认设备状态显示 7J、7 关节。",
            ),
            raw=_raw_lines(text, ("requires a 7-joint arm",), limit=1),
        )

    title = "辨识工具异常退出"
    if exit_code is not None:
        title = f"{title}（退出码 {exit_code}）"
    return Diagnosis(
        title=title,
        summary=(
            "10_identify 没有正常完成，也没有生成结果 YAML。下面保留了工具的错误行。"
        ),
        steps=(
            "确认机械臂空臂、位姿安全（可用“开始前回零”），且串口没有被其它"
            "上位机占用。",
            "看上面的错误行；如果仍然看不懂，把本次日志文件发给维护人员。",
            "排除后重新点“检测设备”，再开始辨识。",
        ),
        raw=_raw_lines(text, _ERROR_MARKERS),
    )


def diagnose_prepare_failure(
    log_text: str,
    action: str = "enable",
    message: str = "",
    exit_code: Optional[int] = None,
) -> Diagnosis:
    """Explain why the reset/enable preflight failed."""
    text = log_text or ""
    low = text.casefold()
    label = "复位" if action == "reset" else "使能"

    if "零重力" in low or "zero_g" in low:
        return Diagnosis(
            title=f"{label}失败：机械臂还在零重力/拖动模式",
            summary=(
                "固件拒绝普通命令，因为零重力保活正在运行（这类命令会改写模式/"
                "看门狗，与保活互相冲突）。"
            ),
            steps=(
                "在 litearm-studio 里退出零重力/拖动模式（或点“停止”）。",
                "关闭其它占用串口的上位机。",
                "重新点“检测设备”后再开始。",
            ),
            raw=_raw_lines(text, ("零重力", "zero_g"), limit=1),
        )

    if any(
        needle in low
        for needle in (
            "占用",
            "flock",
            "busy",
            "permission",
            "access denied",
            "拒绝访问",
            "no such file",
            "打开串口",
        )
    ):
        return Diagnosis(
            title=f"{label}失败：串口不可用（被占用或无权限）",
            summary=(
                "工具打不开串口：可能是 litearm-studio、VR 桥接或其它上位机还占着"
                "设备，也可能是 USB 已掉线。"
            ),
            steps=(
                "关闭 litearm-studio、VR 桥接等占用串口的程序。",
                "重新插拔 USB，回到本窗口点“刷新”，再点“检测设备”。",
                "确认当前用户有 dialout 权限（终端执行 id，输出里应包含 dialout）。",
            ),
            raw=_raw_lines(text, ("占用", "flock", "busy", "permission", "打开串口")),
        )

    if any(needle in low for needle in ("超时", "timeout", "无应答")):
        return Diagnosis(
            title=f"{label}超时：设备无响应",
            summary="命令发出后固件没有在限定时间内应答。",
            steps=(
                "检查 USB 线缆和 24V 电源，确认控制箱正常上电。",
                "重新插拔 USB 并“刷新”端口。",
                "用 litearm-cpp status 确认状态帧正常后再试。",
            ),
            raw=_raw_lines(text, ("超时", "timeout", "无应答")),
        )

    if any(
        needle in low
        for needle in (
            "commandrejected",
            "err [",
            "拒绝",
            "rejected",
            "未登记的固件错误码",
        )
    ):
        return Diagnosis(
            title=f"{label}被固件拒绝",
            summary=(
                "固件返回了错误码，常见原因是未清除的关节故障、急停、过温或参数问题。"
            ),
            steps=(
                "用 litearm-cpp status 或 litearm-studio 的“诊断”页查看关节故障码。",
                "排除急停/碰撞/过温后先“复位”或重启控制箱。",
                "如果错误码提示“未登记”，说明固件比 SDK 新，需要升级工具。",
            ),
            raw=_raw_lines(
                text, ("commandrejected", "err [", "拒绝", "rejected"), limit=2
            ),
        )

    title = f"{label}失败"
    if exit_code is not None:
        title = f"{title}（退出码 {exit_code}）"
    return Diagnosis(
        title=title,
        summary=f"{label}命令没有成功完成，机械臂没有进入可辨识状态。",
        steps=(
            "确认机械臂已上电、急停未按下、串口未被其它程序占用。",
            "用 litearm-cpp status 检查链路和关节状态。",
            "看上面的错误行；必要时把日志发给维护人员。",
            "排除后重新“检测设备”再开始。",
        ),
        raw=_raw_lines(text, _ERROR_MARKERS),
    )
