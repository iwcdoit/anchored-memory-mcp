"""Core configuration and runtime paths for Coding Memory MCP."""

from dataclasses import dataclass
import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]

_EMBED_PROFILES: dict[str, tuple[str, str | None, str, int, str]] = {
    "zh": (
        "BAAI/bge-small-zh-v1.5",
        "7999e1d3359715c523056ef9478215996d62a620",
        "bge-small-zh-v1.5",
        512,
        "为这个句子生成表示以用于检索相关文章：",
    ),
    "en": (
        "BAAI/bge-small-en-v1.5",
        None,
        "bge-small-en-v1.5",
        384,
        "Represent this sentence for searching relevant passages: ",
    ),
}


def _build_runtime_config() -> "RuntimeConfig":
    embed_lang = os.environ.get("CMEM_EMBED_LANG", "zh").strip().lower()
    profile = _EMBED_PROFILES.get("en" if embed_lang.startswith("en") else "zh", _EMBED_PROFILES["zh"])
    default_repo, default_rev, default_alias, default_dim, default_prefix = profile

    model_repo = os.environ.get("CMEM_MODEL_REPO", default_repo)
    model_revision = os.environ.get("CMEM_MODEL_REVISION", default_rev or "") or None
    model_alias = os.environ.get("CMEM_MODEL_ALIAS", default_alias)
    vector_dim = int(os.environ.get("CMEM_VECTOR_DIM", str(default_dim)))
    query_instruction = os.environ.get("CMEM_QUERY_PREFIX", default_prefix)

    return RuntimeConfig(
        embed_lang="en" if embed_lang.startswith("en") else "zh",
        model_repo=model_repo,
        model_revision=model_revision,
        model_alias=model_alias,
        vector_dim=vector_dim,
        query_instruction=query_instruction,
    )


@dataclass(frozen=True)
class RuntimeConfig:
    embed_lang: str = "zh"
    model_repo: str = "BAAI/bge-small-zh-v1.5"
    model_revision: str | None = "7999e1d3359715c523056ef9478215996d62a620"
    model_alias: str = "bge-small-zh-v1.5"
    vector_dim: int = 512
    query_instruction: str = "为这个句子生成表示以用于检索相关文章："
    similarity_threshold: str = "0.45"
    mcp_port: int = 8000
    embed_port: int = 8001
    site_port: int = 8088

    @property
    def data_root(self) -> Path:
        raw = os.environ.get("CMEM_DATA_DIR", str(ROOT_DIR / "var"))
        return Path(raw).expanduser().resolve()

    @property
    def notes_dir(self) -> Path:
        return self.data_root / "notes"

    @property
    def config_dir(self) -> Path:
        return self.data_root / "config"

    @property
    def cache_dir(self) -> Path:
        return self.data_root / "cache" / "huggingface"


CFG = _build_runtime_config()
