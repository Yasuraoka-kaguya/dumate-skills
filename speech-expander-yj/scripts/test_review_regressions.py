# -*- coding: utf-8 -*-
"""Acceptance regressions for the independent v1.7.0-yj review.

These tests exercise the boundaries between the interactive prompt builder,
dynamic style extraction/loading, learning metadata, quality gates and the
main entry.  They use synthetic text only and write temporary artefacts to
temporary directories.

Run from the skill root:
    python -m unittest discover -s scripts -p "test_*.py" -v
"""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import style_extractor as style_extractor_module
from interaction_engine import InteractionEngine
from prompt_builder import normalize_speech_type, normalize_style_tone
from quality_checker import DEFAULT_CHECKLIST, check_style
from rhetoric_metrics import is_unsuitable_material_expression
from speech_humanizer import SpeechHumanizer
from style_extractor import StyleExtractor, extract_style_from_files
from style_learner import learn_style
from style_resolver import resolve_style_layers
from test_yunc_material_upgrade import BAD_SPEECH, VALID_MATERIAL_PARAS


def _run_entry(*args, timeout=120):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "entry.py"), *args],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
    )


class TestReviewRegressions(unittest.TestCase):
    def test_speech_term_replacements_need_explicit_opt_in(self):
        """Normal industry wording is kept unless the caller opts in."""
        default_report = SpeechHumanizer(None, "speech").humanize(BAD_SPEECH)
        self.assertEqual(default_report["humanized"], BAD_SPEECH)
        self.assertFalse(default_report["rewrites_applied"])
        self.assertTrue(default_report["term_suggestions"])

        opted_in = SpeechHumanizer(
            None, "speech", apply_term_replacements=True
        ).humanize(BAD_SPEECH)
        self.assertTrue(opted_in["rewrites_applied"])
        self.assertIn("产教融合、校企协同", opted_in["humanized"])
        self.assertNotIn("产学研合作", opted_in["humanized"])

    def test_interactive_builder_normalizes_alias_and_uses_material_rules(self):
        self.assertEqual(normalize_speech_type("签约致辞"), "address_material")
        engine = InteractionEngine(skill_base_dir=ROOT)
        for requested_type in ("签约致辞", "address_material"):
            prompt = engine.build_prompt_from_collected(
                {
                    "speech_type": requested_type,
                    "style_profile": "yunc",
                    "outline": "介绍合作安排",
                },
                original_input="请按签约致辞准备材料。",
            )
            self.assertIn("文体模式：材料型谈参（material）", prompt)
            self.assertIn("当前为材料型谈参（material）", prompt)
            self.assertIn("材料型签约致辞（谈参型）", prompt)
            self.assertNotIn("常规讲话稿", prompt)

    def test_material_extractor_does_not_learn_banned_slogans(self):
        extractor = StyleExtractor()
        allowed = [
            pattern for pattern in extractor.JINJU_PATTERNS
            if not is_unsuitable_material_expression(pattern)
        ]
        self.assertTrue(allowed)
        sample = (
            "今天我们用真抓实干、久久为功推进工作，"
            + "，".join(allowed)
            + "。"
        )
        fingerprint = extractor.analyze(sample, material=True)
        learned = set(fingerprint["jinju_frequency"])
        self.assertTrue(learned)
        self.assertTrue(learned.issubset(set(allowed)))
        self.assertFalse(learned & {"真抓实干", "久久为功", "浪潮奔涌"})
        self.assertEqual(fingerprint["style_mode"], "material")

    def test_dynamic_material_profile_has_markers_and_reloads_sidecar(self):
        text = "\n".join(VALID_MATERIAL_PARAS)
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            source = tmpdir / "history.txt"
            source.write_text(text, encoding="utf-8")
            profile_dir = tmpdir / "profiles"
            profile_dir.mkdir()
            with patch.object(style_extractor_module, "STYLE_DIR", profile_dir):
                fingerprint, markdown_path = extract_style_from_files(
                    [str(source)], leader_name="回归动态", material=True
                )
            markdown_path = Path(markdown_path)
            sidecar = markdown_path.with_suffix(".json")
            self.assertTrue(markdown_path.is_file())
            self.assertTrue(sidecar.is_file())
            self.assertEqual(fingerprint["style_mode"], "material")
            markdown = markdown_path.read_text(encoding="utf-8")
            self.assertIn("提取方式：动态分析", markdown)
            self.assertIn("文体模式：材料型谈参（material）", markdown)
            self.assertEqual(
                json.loads(sidecar.read_text(encoding="utf-8"))["style_mode"],
                "material",
            )

            resolved = resolve_style_layers(str(markdown_path), skill_root=ROOT)
            self.assertTrue(resolved["loaded"])
            self.assertEqual(resolved["profile_path"], str(markdown_path))
            self.assertEqual(resolved["profile_data"]["style_mode"], "material")

            # The interactive route also honours a material profile when the
            # requested speech type is an ordinary summary.
            engine = InteractionEngine(skill_base_dir=ROOT)
            prompt = engine.build_prompt_from_collected(
                {
                    "speech_type": "summary",
                    "style_profile": str(markdown_path),
                    "outline": "介绍合作安排",
                }
            )
            self.assertIn("当前为材料型谈参（material）", prompt)

    def test_entry_material_profile_overrides_auto_mode_for_summary(self):
        material_text = "\n".join(VALID_MATERIAL_PARAS)
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            # An external material profile with a full path must survive
            # resolution; this used to be truncated to its file stem.
            profile = tmpdir / "回归材料档案.json"
            profile.write_text(
                json.dumps(
                    {"leader_name": "回归测试", "style_mode": "material"},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            content = tmpdir / "content.md"
            content.write_text(material_text, encoding="utf-8")
            output = tmpdir / "result.json"
            proc = _run_entry(
                "--outline", "校企合作致辞",
                "--content", str(content),
                "--type", "summary",
                "--style", str(profile),
                "--confirm-review",
                "--no-post-review",
                "--no-feedback",
                "--output", str(output),
            )
            self.assertTrue(output.exists(), proc.stdout + "\n" + proc.stderr)
            result = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(proc.returncode, 0, proc.stdout + "\n" + proc.stderr)
            self.assertNotEqual(result["status"], "blocked")
            self.assertEqual(result["content_style_mode"], "material")
            self.assertEqual(result["parameters"]["style_mode"], "material")
            self.assertIn("当前为材料型谈参（material）", result["expansion_prompt"])
            self.assertEqual(result.get("material_blocking_errors", []), [])
            self.assertTrue(output.with_suffix(".docx").exists())

    def test_political_issue_is_error_and_blocks_material_docx(self):
        bad_political = [
            {"text": "我们要贯彻落实总书记重要指示，推动合作事项落实。"}
        ]
        style = check_style(
            bad_political, DEFAULT_CHECKLIST["style"], style_mode="material"
        )
        political = style["political_accuracy"]
        self.assertFalse(political["passed"])
        self.assertEqual(political["severity"], "error")
        self.assertTrue(political["issues"])
        self.assertTrue(all(i["severity"] == "error" for i in political["issues"]))
        self.assertIn(
            "political_forbidden_phrase",
            {i["code"] for i in political["issues"]},
        )

        material_text = "\n".join(VALID_MATERIAL_PARAS).replace(
            "感谢各位来宾。",
            "感谢各位来宾。我们要贯彻落实总书记重要指示，推动合作事项落实。",
            1,
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            content = tmpdir / "political.md"
            content.write_text(material_text, encoding="utf-8")
            output = tmpdir / "political.json"
            proc = _run_entry(
                "--outline", "校企合作致辞",
                "--content", str(content),
                "--type", "address_material",
                "--confirm-review",
                "--no-post-review",
                "--no-feedback",
                "--output", str(output),
            )
            self.assertTrue(output.exists(), proc.stdout + "\n" + proc.stderr)
            result = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(proc.returncode, 1, proc.stdout + "\n" + proc.stderr)
            self.assertEqual(result["status"], "blocked")
            self.assertFalse(output.with_suffix(".docx").exists())
            self.assertTrue(
                any(
                    "political_forbidden_phrase" in item
                    for item in result.get("material_blocking_errors", [])
                ),
                result.get("material_blocking_errors"),
            )

    def test_learner_document_type_alias_enables_material_guard(self):
        sample = "\n".join(VALID_MATERIAL_PARAS)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "签约致辞历史稿.txt"
            source.write_text(sample, encoding="utf-8")
            profile = learn_style(
                tmp,
                leader_name="回归学习",
                speech_type="leader_speech",
                document_type="签约致辞",
            )
        self.assertEqual(profile.get("style_mode"), "material")
        inference = profile.get("learning_metadata", {}).get("style_mode_inference", {})
        self.assertIn("document_type/scene_context", inference.get("method", ""))

    def test_style_tone_and_reference_draft_are_collected_and_prioritized(self):
        rules = json.loads((ROOT / "config" / "interaction_rules.json").read_text(encoding="utf-8"))
        dims = rules["input_parsing"]["dimensions"]
        self.assertEqual(len(dims), 13)
        dim_ids = [item["id"] for item in dims]
        self.assertIn("style_tone", dim_ids)
        self.assertIn("reference_draft", dim_ids)
        self.assertIn("style_tone", rules["popup_questions"])
        self.assertIn("reference_draft", rules["popup_questions"])
        self.assertIn("style_tone", rules["popup_rules"]["priority_order"])
        self.assertEqual(normalize_style_tone("材料型谈参"), "material")
        self.assertEqual(normalize_style_tone("礼仪致辞"), "ceremonial")
        self.assertEqual(normalize_style_tone("动员讲话"), "mobilizing")
        engine = InteractionEngine(skill_base_dir=ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            ref = Path(tmp) / "参考原稿.md"
            ref.write_text("同志们：今天，我们共商合作。第一，坚持务实；第二，坚持共赢。", encoding="utf-8")
            parsed = engine.process_input(
                f"主题是产教融合，背景是校企合作会议，提纲：一是回顾合作，二是下一步安排。"
                f"文体基调：材料型谈参；参考原稿：{ref}"
            )
            self.assertEqual(parsed["parsed_dimensions"]["style_tone"]["value"], "material")
            self.assertEqual(parsed["parsed_dimensions"]["reference_draft"]["value"], str(ref))
            prompt = engine.build_prompt_from_collected(
                {
                    "speech_type": "summary",
                    "style_profile": "yunc",
                    "outline": "回顾合作\n下一步安排",
                    "style_tone": "material",
                    "reference_draft": str(ref),
                }
            )
            self.assertIn("文体基调：材料型谈参", prompt)
            self.assertIn("当前为材料型谈参（material）", prompt)
            self.assertIn("最高优先级：参考原稿仿写", prompt)
            self.assertIn("第一优先", prompt)
            self.assertIn("不照抄原稿的事实", prompt)
            self.assertIn(ref.read_text(encoding="utf-8"), prompt)

    def test_entry_style_tone_overrides_default_type_and_loads_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            ref = tmpdir / "参考致辞.txt"
            ref.write_text("各位来宾，大家好！今天，我们相聚于此，共叙友谊、共话合作。", encoding="utf-8")
            output = tmpdir / "ceremonial.json"
            proc = _run_entry(
                "--outline", "在校企合作签约仪式上的致辞",
                "--style-tone", "ceremonial",
                "--reference-draft", str(ref),
                "--confirm-review",
                "--no-post-review",
                "--no-feedback",
                "--output", str(output),
            )
            self.assertTrue(output.exists(), proc.stdout + "\n" + proc.stderr)
            result = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result["parameters"]["speech_type"], "address")
            self.assertEqual(result["parameters"]["style_tone"], "ceremonial")
            self.assertEqual(result["parameters"]["style_mode"], "speech")
            self.assertTrue(result["reference_draft_status"]["loaded"])
            self.assertIn("最高优先级：参考原稿仿写", result["expansion_prompt"])
            self.assertIn("共叙友谊、共话合作", result["expansion_prompt"])
            self.assertFalse(output.with_suffix(".docx").exists())

    def test_style_extractor_is_valid_python311_syntax(self):
        source = Path(style_extractor_module.__file__).read_text(encoding="utf-8")
        # feature_version rejects newer syntax such as backslashes in older
        # f-string expression grammars even when tests run on Python 3.12+.
        ast.parse(source, filename="style_extractor.py", feature_version=(3, 11))


if __name__ == "__main__":
    unittest.main()
