"""Shared style-profile loading and layer resolution for both entry points."""

import json
from pathlib import Path


LAYER1_PARAMETERS = {
    "opening_signature": "根据会议安排",
    "closing_signature": "谢谢大家。",
    "tone": "中性",
    "sentence_style": "先报结果，再讲材料里站得住的原因",
    "data_rule": "只用用户给出的数字，不编造，不把收入差额说成利润差额",
}

GENERIC_NAMES = {"", "generic", "通用", "通用风格", "generic.md"}
SXysd_NAMES = {"sxysd", "yunc", "云时代", "山西云时代", "山西云时代行业风格"}
NON_LEADER_NAMES = GENERIC_NAMES | SXysd_NAMES | {"academic", "government", "enterprise"}


def _normal_name(value):
    if value is None:
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    path = Path(raw)
    return path.stem if path.suffix else raw


def _candidate_names(name):
    stem = _normal_name(name)
    if not stem:
        return []
    names = [stem]
    if stem.endswith("_profile"):
        names.append(stem[:-8])
    else:
        names.append(f"{stem}_profile")
    if stem.startswith("leader_"):
        names.append(stem[7:])
    else:
        names.append(f"leader_{stem}")
    return list(dict.fromkeys(names))


def _profile_roots(skill_root, custom_profile_dir=None):
    roots = []
    if custom_profile_dir:
        custom = Path(custom_profile_dir)
        if custom.exists():
            roots.append(custom)
    roots.extend([
        Path(skill_root) / "references" / "style_profiles",
    ])
    return list(dict.fromkeys(roots))


def _find_profile(name, skill_root, custom_profile_dir=None):
    raw = str(name or "").strip()
    explicit = Path(raw) if raw else None
    if explicit and explicit.is_file() and not explicit.name.startswith("_"):
        return explicit

    for root in _profile_roots(skill_root, custom_profile_dir):
        for stem in _candidate_names(name):
            for suffix in (".md", ".json"):
                path = root / f"{stem}{suffix}"
                if path.is_file() and not path.name.startswith("_"):
                    return path
    return None


def _profile_markdown(data):
    tone = (data.get("tone_profile") or {}).get("dominant_tone")
    if not tone:
        tone = (data.get("style_overrides") or {}).get("tone") or "未提取"
    name = data.get("leader_name") or data.get("profile_id") or "个人风格档案"
    level = data.get("level") or "未提供"
    words = (data.get("vocabulary_fingerprint") or {}).get("high_freq_words") or []
    phrases = (data.get("vocabulary_fingerprint") or {}).get("signature_phrases") or []
    return (
        f"# 领导个人画像：{name}\n\n"
        f"## 身份标识\n**风格名称**: {name}\n**职务层级**: {level}\n\n"
        f"## 核心气质\n**\"{tone}\"**\n\n"
        f"## 语言特征\n高频词：{'、'.join(words[:20]) or '未提取'}\n"
        f"标志性短语：{'、'.join(phrases[:20]) or '未提取'}\n\n"
        "## 完整画像数据\n```json\n"
        f"{json.dumps(data, ensure_ascii=False, indent=2)}\n```\n"
    )


def _load_profile(path):
    if path is None:
        return None, "", "", None
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(raw)
        return data, _profile_markdown(data), "json", path
    # Dynamically extracted material profiles are Markdown for humans, with
    # the same fingerprint stored in a JSON sidecar.  Load that structured
    # source when present so style_mode=material is not lost on reload.
    sidecar = path.with_suffix(".json")
    if (sidecar.is_file() and "提取方式：动态分析" in raw
            and ("文体模式：材料型谈参（material）" in raw or "风格模式：material" in raw)):
        data = json.loads(sidecar.read_text(encoding="utf-8"))
        return data, raw, "json", path
    return None, raw, "markdown", path


def _leader_overrides(profile):
    overrides = {}
    fingerprint = profile.get("vocabulary_fingerprint") or {}
    if fingerprint.get("high_freq_words"):
        overrides["high_freq_words"] = fingerprint["high_freq_words"][:12]
    if fingerprint.get("signature_phrases"):
        overrides["signature_phrases"] = fingerprint["signature_phrases"]
    tone = (profile.get("tone_profile") or {}).get("dominant_tone")
    if tone:
        overrides["tone"] = tone
    deep = profile.get("deep_style_analysis") or {}
    if deep.get("opening_pattern"):
        overrides["opening_pattern"] = deep["opening_pattern"]
    if deep.get("ending_pattern"):
        overrides["closing_pattern"] = deep["ending_pattern"]
    overrides.update(profile.get("style_overrides") or {})
    return overrides


def resolve_style_layers(style_name=None, leader_profile_id=None, skill_root=None, custom_profile_dir=None):
    """Resolve style mode, profile text, preset, and final parameters in one place.

    Modes:
    - 未传风格名：默认使用山西云时代行业层（yunc/sxysd），不叠加个人画像。
    - generic: Layer 1 plus generic.md; no industry preset.
    - sxysd: Layers 1 and 2.
    - a named leader profile: Layers 1, 2 (SXYSd), and 3.
    - academic: Layer 1 and the selected profile, without the SXYSd preset.
    """
    root = Path(skill_root or Path(__file__).parent.parent)
    raw_style_name = str(style_name or "").strip()
    requested = _normal_name(style_name).strip() or "yunc"
    explicit_profile = Path(raw_style_name) if raw_style_name else None
    use_explicit_profile = bool(
        explicit_profile
        and explicit_profile.is_file()
        and not explicit_profile.name.startswith("_")
    )
    requested_key = requested.casefold()
    if requested_key in {name.casefold() for name in GENERIC_NAMES}:
        requested = "generic"
    elif requested_key in {name.casefold() for name in SXysd_NAMES}:
        requested = "sxysd"

    generic_path = root / "references" / "style_profiles" / "generic.md"
    sxysd_path = root / "references" / "style_profiles" / "sxysd.md"
    selected_path = None
    selected_data = None
    selected_text = ""
    selected_format = ""
    fallback = False
    error = ""

    if leader_profile_id:
        selected_path = _find_profile(leader_profile_id, root, custom_profile_dir)
    elif use_explicit_profile:
        # A full path may live outside the bundled/custom profile folders
        # (for example beside a dynamically extracted Markdown sidecar).
        # Do not discard its directory with ``_normal_name``.
        selected_path = explicit_profile
    elif requested not in NON_LEADER_NAMES:
        selected_path = _find_profile(requested, root, custom_profile_dir)

    if selected_path:
        try:
            selected_data, selected_text, selected_format, selected_path = _load_profile(selected_path)
        except (OSError, json.JSONDecodeError) as exc:
            error = f"无法读取风格档案 {selected_path}: {exc}"
            selected_path = None
            selected_data = None
            selected_text = ""
            selected_format = ""

    if leader_profile_id and not selected_path:
        error = error or f"未找到领导画像文件: {leader_profile_id}"

    is_leader = bool(
        leader_profile_id
        or use_explicit_profile
        or (selected_path and requested not in NON_LEADER_NAMES)
    )
    if requested == "sxysd" and not is_leader:
        mode = "sxysd"
        preset_name = "sxysd"
        profile_path = sxysd_path if sxysd_path.is_file() else None
        profile_text = profile_path.read_text(encoding="utf-8") if profile_path else ""
        profile_format = "markdown" if profile_path else "builtin"
        profile_data = None
        fallback = profile_path is None
    elif is_leader:
        mode = "leader"
        preset_name = "sxysd"
        industry_text = sxysd_path.read_text(encoding="utf-8") if sxysd_path.is_file() else ""
        profile_text = "\n\n---\n\n".join(part for part in (industry_text, selected_text) if part)
        profile_path = selected_path
        profile_format = selected_format or "builtin"
        profile_data = selected_data
        fallback = selected_path is None
    elif requested == "academic":
        mode = "academic"
        preset_name = "academic"
        profile_path = selected_path or (generic_path if generic_path.is_file() else None)
        profile_text = selected_text or (profile_path.read_text(encoding="utf-8") if profile_path else "")
        profile_format = selected_format or ("markdown" if profile_path else "builtin")
        profile_data = selected_data
        fallback = selected_path is None
    else:
        mode = "generic"
        preset_name = "generic"
        profile_path = generic_path if generic_path.is_file() else None
        profile_text = selected_text if selected_path else (profile_path.read_text(encoding="utf-8") if profile_path else "")
        profile_format = selected_format if selected_path else ("markdown" if profile_path else "builtin")
        profile_data = selected_data
        fallback = profile_path is None or requested not in GENERIC_NAMES

    merged = dict(LAYER1_PARAMETERS)
    trace = [{"parameter": key, "value": value, "source": "layer1"} for key, value in merged.items()]
    preset_data = {}
    # v1.7.0: yunc_preset.json 是山西云时代的当前唯一事实源；旧文件名保留兜底，
    # 避免已有安装升级时因为文件未覆盖而丢行业层。
    preset_path = root / "references" / "presets" / "yunc_preset.json"
    if not preset_path.is_file():
        preset_path = root / "references" / "presets" / "sxysd_preset.json"
    if preset_name == "sxysd" and preset_path.is_file():
        try:
            preset_data = json.loads(preset_path.read_text(encoding="utf-8"))
            for key, value in preset_data.items():
                if str(key).startswith("_"):
                    continue
                merged[key] = value
                trace.append({"parameter": key, "value": value, "source": "layer2"})
        except (OSError, json.JSONDecodeError) as exc:
            error = error or f"无法读取山西云时代 preset: {exc}"

    overrides_applied = []
    if selected_data and is_leader:
        for key, value in _leader_overrides(selected_data).items():
            merged[key] = value
            item = {"parameter": key, "leader_value": value, "source": "layer3"}
            overrides_applied.append(item)
            trace.append({"parameter": key, "value": value, "source": "layer3"})

    if not profile_text:
        profile_text = "# 通用风格\n\n## 核心气质\n中性、克制；只使用用户提供的事实和数据。"
        profile_format = "builtin"
        fallback = True

    leader_name = (selected_data or {}).get("leader_name", "")
    resolved_name = leader_name or (selected_path.stem if selected_path else requested or "generic")
    if mode == "generic" and fallback:
        resolved_name = "generic"
    if resolved_name.endswith("_profile"):
        resolved_name = resolved_name[:-8]
    return {
        "style_mode": mode,
        "style_name": resolved_name,
        "profile_text": profile_text,
        "profile_data": selected_data,
        "profile_format": profile_format,
        "profile_path": str(profile_path) if profile_path else "",
        "profile_fallback": fallback,
        "merged_parameters": merged,
        "merge_trace": trace,
        "overrides_applied": overrides_applied,
        "loaded": bool(selected_path and is_leader),
        "leader_profile_id": leader_profile_id or (leader_name if is_leader else ""),
        "leader_name": leader_name,
        "leader_path": str(selected_path) if is_leader and selected_path else "",
        "base_preset": preset_data.get("preset_id", preset_name) if preset_data else preset_name,
        "preset_loaded": bool(preset_data),
        "merge_rule": "领导画像覆盖 > 山西云时代行业 preset > 公文基线" if is_leader else (
            "山西云时代行业 preset > 公文基线" if preset_name == "sxysd" else "公文基线 + 通用风格档案"
        ),
        "error": error,
        "fallback": "通用风格回退" if fallback else "",
    }
