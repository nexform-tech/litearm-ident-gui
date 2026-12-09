"""Unit tests for the failure-to-guidance mapping."""

from __future__ import annotations

import unittest

from litearm_ident_gui import diagnostics

PAYLOAD_LOG = """\
$ /tools/10_identify --port /dev/ttyACM0 --go --cycles 6
home done: q=[-0.000, 0.000, -0.001, 0.000, -0.001, 0.001, 0.000]
capturing segment 1/2 ...
出错: capture_center: payload mass is non-zero; identification assumes an empty arm
"""


class IdentifyDiagnosisTest(unittest.TestCase):
    def test_payload_mass_is_explained_with_studio_steps(self):
        diagnosis = diagnostics.diagnose_identify_failure(PAYLOAD_LOG, exit_code=1)
        self.assertIn("末端负载", diagnosis.title)
        self.assertIn("空臂", diagnosis.summary)
        body = diagnosis.render()
        self.assertIn("litearm-studio", body)
        self.assertIn("末端负载", body)
        self.assertIn("1. ", body)
        self.assertIn("payload mass is non-zero", diagnosis.raw)
        # The command line is not error output and must not be quoted back.
        self.assertNotIn("$ /tools/10_identify", body)

    def test_soft_limit_failure_points_at_home_first(self):
        diagnosis = diagnostics.diagnose_identify_failure(
            "出错: capture_center: current pose is outside the soft limits; "
            "use --home-first or move the arm to a safe pose\n",
            exit_code=1,
        )
        self.assertIn("软限位", diagnosis.title)
        self.assertIn("开始前回零", diagnosis.render())

    def test_fk_mismatch_is_not_silently_ignored(self):
        diagnosis = diagnostics.diagnose_identify_failure(
            "出错: capture_center: host FK does not match firmware TCP "
            "(position error 0.02 m); aborting before motion\n",
            exit_code=1,
        )
        self.assertIn("TCP", diagnosis.title)
        self.assertIn("不要忽略", diagnosis.render())

    def test_joint_fault_is_explained(self):
        diagnosis = diagnostics.diagnose_identify_failure(
            "出错: capture_center: joint fault during streaming\n", exit_code=1
        )
        self.assertIn("关节故障", diagnosis.title)
        self.assertIn("joint_fault", diagnosis.render())

    def test_move_timeout_points_at_installation_parameters(self):
        diagnosis = diagnostics.diagnose_identify_failure(
            "出错: 未到位, 超时 15s (已静止: max|dq|=0.001)\n", exit_code=1
        )
        self.assertIn("安装方式", diagnosis.title)
        body = diagnosis.render()
        self.assertIn("重力向量", body)
        self.assertIn("litearm-studio", body)
        self.assertIn("未到位", diagnosis.raw)

    def test_still_moving_timeout_is_covered(self):
        diagnosis = diagnostics.diagnose_identify_failure(
            "出错: 未到位: 等到 15s 时臂**仍在运动** (max|dq|=0.21)\n",
            exit_code=1,
        )
        self.assertIn("安装方式", diagnosis.title)
        self.assertIn("仍在运动", diagnosis.raw)

    def test_cartesian_timeout_is_covered(self):
        diagnosis = diagnostics.diagnose_identify_failure(
            "出错: move_p 未到目标位姿, 超时 5s\n", exit_code=1
        )
        self.assertIn("安装方式", diagnosis.title)
        self.assertIn("未到目标位姿", diagnosis.raw)

    def test_unknown_failure_keeps_exit_code_and_error_line(self):
        diagnosis = diagnostics.diagnose_identify_failure(
            "some setup output\n出错: something unexpected happened\n",
            exit_code=2,
        )
        self.assertIn("退出码 2", diagnosis.title)
        self.assertIn("something unexpected", diagnosis.raw)
        self.assertIn("日志", diagnosis.render())


class PrepareDiagnosisTest(unittest.TestCase):
    def test_zero_g_mode_is_named(self):
        diagnosis = diagnostics.diagnose_prepare_failure(
            "出错: enable(1): ERR [10,51] —— 零重力保活正在进行, 拒绝其它下行命令\n",
            action="enable",
        )
        self.assertIn("零重力", diagnosis.title)
        self.assertIn("litearm-studio", diagnosis.render())

    def test_busy_port_is_named(self):
        diagnosis = diagnostics.diagnose_prepare_failure(
            "无法打开串口 /dev/ttyACM0: 设备或资源忙 (Device or resource busy)\n",
            action="enable",
        )
        self.assertIn("串口不可用", diagnosis.title)
        self.assertIn("dialout", diagnosis.render())

    def test_timeout_is_named(self):
        diagnosis = diagnostics.diagnose_prepare_failure(
            "使能超时（设备无响应）\n", action="enable"
        )
        self.assertIn("超时", diagnosis.title)
        self.assertIn("status", diagnosis.render())

    def test_firmware_rejection_is_named(self):
        diagnosis = diagnostics.diagnose_prepare_failure(
            "出错: enable(1): ERR [10,04] —— CommandRejectedError: 拒绝\n",
            action="enable",
        )
        self.assertIn("固件拒绝", diagnosis.title)
        self.assertIn("复位", diagnosis.render())

    def test_reset_label_is_used(self):
        diagnosis = diagnostics.diagnose_prepare_failure(
            "出错: something bad\n", action="reset", exit_code=1
        )
        self.assertIn("复位失败", diagnosis.title)


if __name__ == "__main__":
    unittest.main()
