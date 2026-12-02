"""Lightweight bilingual (zh / en) localization utilities for the CLI."""

import os
from typing import Literal

Lang = Literal["zh", "en"]


def normalize_lang(raw: str | None) -> Lang | None:
    if not raw:
        return None
    lowered = raw.strip().lower()
    if lowered.startswith("zh"):
        return "zh"
    if lowered.startswith("en"):
        return "en"
    return None


def detect_lang(explicit: str | None = None) -> Lang:
    """Resolve CLI display language from explicit flag -> CMEM_LANG -> system locale."""
    chosen = normalize_lang(explicit) or normalize_lang(os.environ.get("CMEM_LANG"))
    if chosen:
        return chosen
    for env_key in ("LC_ALL", "LC_MESSAGES", "LANG"):
        locale_lang = normalize_lang(os.environ.get(env_key))
        if locale_lang:
            return locale_lang
    return "en"


def extract_argv_lang(argv: list[str]) -> Lang:
    """Pre-scan sys.argv so --help output also respects --lang zh|en."""
    for idx, arg in enumerate(argv):
        if arg == "--lang" and idx + 1 < len(argv):
            parsed = normalize_lang(argv[idx + 1])
            if parsed:
                return parsed
        elif arg.startswith("--lang="):
            parsed = normalize_lang(arg.split("=", 1)[1])
            if parsed:
                return parsed
    return detect_lang()


def tr(lang: Lang, zh: str, en: str) -> str:
    return zh if lang == "zh" else en
