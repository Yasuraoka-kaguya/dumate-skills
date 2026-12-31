# -*- coding: utf-8 -*-
"""Regression tests for the v1.7.0-yj yunc/material upgrade.

Run from the skill root:
    python -m unittest scripts.test_yunc_material_upgrade -v
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from config_manager import load_config
from quality_checker import DEFAULT_CHECKLIST, check_style, check_structure
from rhetoric_metrics import analyze_rhetoric_metrics, material_metric_violations
from speech_humanizer import GoldenSentenceInjector, RhythmOptimizer, SpeechHumanizer
from style_resolver import resolve_style_layers


# 仅用于规则回归的合成样例：机构、日期和事项不代表真实合作事实。
VALID_MATERIAL_PARAS = [
    "尊敬的各位领导、各位来宾，老师们、同学们：大家好！今天，我们举行山西云时代技术有限公司与山西工程职业学院校企合作签约仪式，感谢各位来宾。",
    "根据双方2026年12月22日签署的《校企合作框架协议》，山西云时代技术有限公司与山西工程职业学院先期对接“数据标注”“模型评测”“课程共建”三项任务；协议明确由企业提供真实项目清单，学校组织师生按项目要求完成交付；首批任务安排在2027年春季学期开学后两周内启动，参与学生从大数据技术专业二年级中选拔并留存记录。",
    "教学安排由学校教务处会同二级学院落实，企业工程师每周三下午进入“数据标注实训室”承担实践课程；校内教师负责课前任务分解、过程记录和成绩评定；双方每月最后一个工作日核对课堂出勤、任务完成量和学生反馈，发现进度偏差在五个工作日内调整课表并留存记录。",
    "学生管理执行“双导师”考勤制度，企业导师负责项目规范与安全培训；学校导师负责住宿、请假和日常学习提醒；首次进入企业真实项目环境的同学须完成不少于八学时的安全学习，并通过“平台操作规范”测试后才能领取任务账号；所有过程材料归档到学院实训中心。",
    "合作事项按季度形成清单，清单只写任务名称、责任单位、完成时限和验收依据；未纳入清单的临时需求由双方联络人先登记，再提交项目例会确认；涉及费用、知识产权、学生个人信息的数据处理，依照协议约定和学校管理制度办理；每季度末由双方项目联络人核对一次，有关情况纳入下一季度项目例会检查。",
    "下一步工作按以下安排推进：一是建立2027年春季学期任务台账，由企业项目负责人和学院教研室主任共同签字确认；二是开放“数据标注平台”教学账号，企业于2027年1月15日前提交账号清单和权限说明；三是组织首次联合备课，学校在2027年1月20日前汇总课程安排和教师名单。",
    "项目对接联系人已经确定，企业侧由平台交付部门指定专人负责需求说明，学校侧由二级学院实训负责人负责教学组织；双方约定每周五下午汇总问题，能当场答复的当场答复，需要请示的在三个工作日内反馈；2027年3月底前形成第一次阶段记录，记录内容包括任务数量、完成比例、教师投入时长和下一阶段安排。",
    "学校将按照协议约定和任务清单推进各项合作事项，涉及调整的内容由双方按程序协商。祝愿合作顺利推进，谢谢大家。",
]

BAD_SPEECH = (
    "今天，我们齐聚一堂，共同见证这一重要时刻。浪潮奔涌，让我们携手并肩，"
    "以产学研合作赋能高质量发展。一是强化科技创新；二是深化人才培养；三是坚持合作共赢。"
)


class TestYuncMaterialUpgrade(unittest.TestCase):
    def test_config_default_is_yunc(self):
        cfg = load_config()
        self.assertEqual(cfg["style"]["default_preset"], "yunc")
        self.assertEqual(cfg["style"]["mode"], "speech")

    def test_yunc_alias_loads_yunc_preset_without_personal_profile(self):
        for requested in ("yunc", "sxysd", "山西云时代行业风格"):
            resolved = resolve_style_layers(requested)
            self.assertEqual(resolved["style_mode"], "sxysd")
            self.assertEqual(resolved["base_preset"], "yunc")
            self.assertTrue(resolved["preset_loaded"])
            self.assertFalse(resolved["loaded"], "行业层不能叠加个人画像")
            self.assertIn("产教融合", resolved["merged_parameters"]["preferred_terms"])
            self.assertTrue(resolved["profile_path"].endswith("sxysd.md"))

    def test_material_is_audit_only_and_never_injects(self):
        report = SpeechHumanizer(None, "material").humanize(BAD_SPEECH, section_type="closing")
        self.assertEqual(report["style_mode"], "material")
        self.assertEqual(report["humanized"], BAD_SPEECH)
        self.assertFalse(report["rewrites_applied"])
        self.assertFalse(report["injected_golden"])
        self.assertFalse(report["call_to_action_injected"])
        self.assertEqual(report["changes"], [])
        self.assertTrue(report["quality_issues"])
        # material 模式下两类命中都只用于审计；BANNED 中是政务正常词，
        # 不能把它们误称为必须清除的 AI 填充语。
        self.assertEqual(report["ai_phrase_hits_before"], [])
        self.assertEqual(report["ai_phrase_hits_before"], report["ai_phrase_hits"])
        self.assertEqual(report["banned_phrase_hits_before"], report["banned_phrase_hits"])
        self.assertTrue(report["banned_phrase_hits_before"])
        self.assertIn("浪潮奔涌", {h["phrase"] for h in report["banned_phrase_hits"]})
        for hit in report["ai_phrase_hits"]:
            self.assertEqual(BAD_SPEECH[hit["start"] - 1:hit["end"]], hit["phrase"])

        injector = GoldenSentenceInjector({"style_mode": "material"}, "material")
        text = "这是一句用于检查材料型正文不会被自动注入金句的普通句子。"
        self.assertEqual(injector.inject(text, "closing"), text)

    def test_explicit_speech_overrides_material_profile_flag(self):
        # 长于200字且不含“一是/二是/根据/按照”，speech 才允许在首个分号断行。
        text = "甲" * 210 + "；" + "乙" * 20 + "。"
        optimizer = RhythmOptimizer()
        kept, kept_changes = optimizer.optimize(text, {"style_mode": "material"}, "auto")
        self.assertEqual(kept, text)
        self.assertEqual(kept_changes, [])
        changed, changes = optimizer.optimize(text, {"style_mode": "material"}, "speech")
        self.assertEqual(changed, "甲" * 210 + "；\n" + "乙" * 20 + "。")
        self.assertTrue(any("节奏整理" in item for item in changes))
        again, changes2 = optimizer.optimize(text, {"style_mode": "material"}, "material")
        self.assertEqual(again, text)
        self.assertEqual(changes2, [])

    def test_speech_cleans_terms_and_keeps_original_hit_positions(self):
        report = SpeechHumanizer(None, "speech").humanize(BAD_SPEECH)
        self.assertEqual(report["style_mode"], "speech")
        # 新版 speech 只删明确的 AI 填充语；正常政务词汇、比喻和行业术语
        # 默认只定位/给建议，不能静默改写原稿。
        self.assertFalse(report["rewrites_applied"])
        self.assertEqual(report["humanized"], BAD_SPEECH)
        self.assertEqual(report["ai_phrase_hits_before"], [])
        self.assertEqual(report["banned_phrase_hits"], report["banned_phrase_hits_before"])
        self.assertIn("浪潮奔涌", {h["phrase"] for h in report["banned_phrase_hits"]})
        self.assertIn({"from": "产学研合作", "to": "产教融合、校企协同"}, report["term_suggestions"])
        for hit in report["banned_phrase_hits_before"]:
            self.assertEqual(BAD_SPEECH[hit["start"] - 1:hit["end"]], hit["phrase"])

    def test_speech_cleans_only_explicit_ai_filler(self):
        text = "在当今时代，值得注意的是，久久为功和真抓实干必须坚持。"
        report = SpeechHumanizer(None, "speech").humanize(text)
        self.assertTrue(report["rewrites_applied"])
        self.assertEqual(report["humanized"], "久久为功和真抓实干必须坚持。")
        self.assertEqual(len(report["ai_phrase_hits_before"]), 2)
        self.assertEqual(len(report["ai_phrase_hits"]), 0)

    def test_valid_material_fixture_passes_all_material_metrics(self):
        text = "\n".join(VALID_MATERIAL_PARAS)
        metrics = analyze_rhetoric_metrics(text)
        self.assertEqual(metrics["paragraph_count"], 8)
        self.assertTrue(all(120 <= n <= 250 for n in metrics["substantive_paragraph_lengths"]))
        self.assertEqual(metrics["enumeration_group_count"], 1)
        self.assertEqual(metrics["enumeration_max_items"], 3)
        self.assertEqual(metrics["enumeration_marker_count"], 3)
        self.assertGreaterEqual(metrics["quote_count"], 6)
        self.assertGreaterEqual(metrics["semicolon_count"], 5)
        self.assertGreaterEqual(metrics["verifiable_fact_sentence_ratio"], 0.4)
        self.assertEqual(material_metric_violations(metrics), [])

        paragraphs = [{"text": p} for p in VALID_MATERIAL_PARAS]
        style = check_style(paragraphs, DEFAULT_CHECKLIST["style"], style_mode="material")
        self.assertTrue(style["rhetoric_metrics"]["passed"])
        self.assertEqual(style["rhetoric_metrics"]["issues"], [])
        structure = check_structure(paragraphs, DEFAULT_CHECKLIST["structure"], style_mode="material")
        self.assertTrue(all(item["passed"] for item in structure.values()))

    def test_bad_material_is_reported_as_error(self):
        metrics = analyze_rhetoric_metrics(BAD_SPEECH)
        issues = material_metric_violations(metrics)
        self.assertIn("MATERIAL_BANNED_PHRASES", {i["code"] for i in issues})
        self.assertTrue(any(i["severity"] == "error" for i in issues))

    def test_entry_cli_blocks_bad_material_without_docx(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            content = tmpdir / "bad.md"
            output = tmpdir / "bad.json"
            content.write_text(BAD_SPEECH, encoding="utf-8")
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / "entry.py"), "--outline", "校企合作致辞",
                 "--content", str(content), "--type", "address_material",
                 "--confirm-review", "--no-post-review", "--no-feedback",
                 "--output", str(output)],
                cwd=str(ROOT), env=env, capture_output=True, text=True, encoding="utf-8", timeout=90,
            )
            self.assertTrue(output.exists(), proc.stdout + "\n" + proc.stderr)
            result = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["content_style_mode"], "material")
            self.assertFalse(output.with_suffix(".docx").exists())
            self.assertIn("material_quality_report", result)
            self.assertIn("speech_humanizer_report", result)
            self.assertEqual(result["speech_text"], BAD_SPEECH)
            self.assertEqual(proc.returncode, 1)


if __name__ == "__main__":
    unittest.main()
