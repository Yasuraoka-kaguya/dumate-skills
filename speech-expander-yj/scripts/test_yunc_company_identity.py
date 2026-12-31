# -*- coding: utf-8 -*-
"""Regression tests for the v1.8.0-yj yunc company-identity prompt enhancement.

Run from the skill root:
    python -m unittest scripts.test_yunc_company_identity -v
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

from prompt_builder import build_company_identity_block, build_expansion_prompt
from style_resolver import resolve_style_layers


PRESET_PATH = ROOT / "references" / "presets" / "yunc_preset.json"
SECTION_HEADING = "## 山西云时代企业身份与企情介绍（本行业口径默认启用）"
REQUIRED_TERMS = {"省属国企", "省属国有企业", "铜基材料", "数字信息", "两大主业", "链主企业"}


def _prompt_for(style_name=None, *, speech_type="summary", style_mode="speech", leader_profile_id=None):
    resolved = resolve_style_layers(style_name=style_name, leader_profile_id=leader_profile_id)
    prompt = build_expansion_prompt(
        outline="一、回顾合作基础；二、明确重点任务。",
        speech_type=speech_type,
        style_profile=resolved["style_name"],
        style_parameters=resolved["merged_parameters"],
        style_profile_text=resolved["profile_text"],
        style_mode=style_mode,
        meeting_title="校企合作座谈会",
    )
    return resolved, prompt


class TestYuncCompanyIdentity(unittest.TestCase):
    def test_preset_contains_user_confirmed_identity_material(self):
        data = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], "1.8.0-yj")
        profile = data["company_identity_profile"]
        self.assertTrue(profile["enabled"])
        self.assertEqual(profile["organization"], "山西云时代技术有限公司")
        self.assertTrue(REQUIRED_TERMS.issubset(set(profile["key_terms"])))
        self.assertTrue(REQUIRED_TERMS.issubset(set(data["preferred_terms"])))
        self.assertIn("链主", " ".join(profile["positioning_facts"]))
        self.assertIn("国家超级计算太原中心", profile["approved_reference_text"])
        self.assertIn("产学研协同创新", profile["approved_reference_text"])
        self.assertIn("数字山西建设主力军、主引擎", profile["approved_reference_text"])
        self.assertIn("3B 企业情况", profile["usage_policy"]["material"])

    def test_default_alias_and_leader_profiles_receive_identity_prompt(self):
        cases = [
            ("default", None, None),
            ("yunc", "yunc", None),
            ("sxysd-alias", "sxysd", None),
            ("chinese-alias", "山西云时代行业风格", None),
            ("leader-style", "戎劲光", None),
            ("leader-profile-id", None, "阳军"),
        ]
        for label, style_name, leader_id in cases:
            with self.subTest(label=label):
                resolved, prompt = _prompt_for(style_name, leader_profile_id=leader_id)
                self.assertIn("company_identity_profile", resolved["merged_parameters"])
                self.assertIn(SECTION_HEADING, prompt)
                self.assertIn("高科技省属国有企业", prompt)
                for term in ("铜基材料", "数字信息", "两大主业", "链主企业", "省属国企"):
                    self.assertIn(term, prompt)
                self.assertIn("国家超级计算太原中心", prompt)
                self.assertIn("已确认参考段（可压缩、化用或选取相关句，事实口径不得改变）", prompt)
                self.assertIn("原则上应自然融入一次", prompt)
                self.assertIn("参考段之外的荣誉", prompt)

    def test_generic_and_academic_styles_do_not_get_identity_prompt(self):
        for style_name in ("generic", "academic"):
            with self.subTest(style_name=style_name):
                resolved, prompt = _prompt_for(style_name)
                self.assertNotIn("company_identity_profile", resolved["merged_parameters"])
                self.assertNotIn(SECTION_HEADING, prompt)
                self.assertEqual(build_company_identity_block(resolved["merged_parameters"]), "")
                self.assertNotIn("已确认参考段（可压缩、化用或选取相关句，事实口径不得改变）", prompt)

    def test_material_prompt_maps_identity_to_3b_without_losing_material_rules(self):
        resolved, prompt = _prompt_for("yunc", speech_type="address_material", style_mode="material")
        self.assertIn(SECTION_HEADING, prompt)
        self.assertIn("材料型签约致辞的落位", prompt)
        self.assertIn("3B 企业情况", prompt)
        self.assertIn("不得只写一句空泛赞美", prompt)
        self.assertIn("不得这样做", prompt)
        self.assertIn("当前为材料型谈参（material）", prompt)
        self.assertIn("自然段8–9段", prompt)
        self.assertIn("正文末尾不得附加【AI生成】", prompt)
        self.assertIn("高科技", prompt)

    def test_generic_material_keeps_conditional_template_without_yunc_data(self):
        resolved, prompt = _prompt_for("generic", speech_type="address_material", style_mode="material")
        self.assertNotIn(SECTION_HEADING, prompt)
        self.assertNotIn("approved_reference_text", prompt)
        self.assertIn("若显式使用不含该配置的风格（如 `generic`）", prompt)

    def test_disabled_or_incomplete_configuration_produces_no_block(self):
        self.assertEqual(build_company_identity_block({}), "")
        self.assertEqual(build_company_identity_block({"company_identity_profile": {"enabled": False}}), "")
        self.assertEqual(
            build_company_identity_block({"company_identity_profile": {"enabled": True, "organization": "某公司"}}),
            "",
        )
        self.assertEqual(
            build_company_identity_block(
                {"company_identity_profile": {"enabled": True, "organization": "某公司",
                                               "approved_reference_text": "参考段"}}
            ).splitlines()[0],
            SECTION_HEADING,
        )

    def test_entry_cli_default_injects_but_explicit_generic_does_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            for label, style_args, expected in (
                ("default", [], True),
                ("generic", ["--style", "generic"], False),
            ):
                with self.subTest(label=label):
                    output = tmpdir / f"{label}.json"
                    proc = subprocess.run(
                        [sys.executable, str(SCRIPTS / "entry.py"),
                         "--outline", "一、回顾前期合作；二、明确下一步安排。",
                         "--type", "summary", "--no-feedback", *style_args,
                         "--output", str(output)],
                        cwd=str(ROOT), env=env, capture_output=True, text=True,
                        encoding="utf-8", timeout=90,
                    )
                    self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
                    self.assertTrue(output.exists(), proc.stdout + "\n" + proc.stderr)
                    result = json.loads(output.read_text(encoding="utf-8"))
                    self.assertEqual(result["version"], "1.8.0-yj")
                    prompt = result["expansion_prompt"]
                    self.assertEqual(SECTION_HEADING in prompt, expected)
                    self.assertEqual("company_identity_profile" in result["style_parameters"], expected)
                    self.assertFalse(output.with_suffix(".docx").exists())


if __name__ == "__main__":
    unittest.main()
