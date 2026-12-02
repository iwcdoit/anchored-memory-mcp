"""Bilingual workspace scaffolding (init) and cross-platform Git context inspection."""

from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import re
import subprocess

from .i18n import Lang, tr

_AGENT_HOOK = (
    "# Agent Instructions\n"
    "Read and follow `.ai/AI_CONTEXT.md` and `.ai/MEMORY_POLICY.md` before starting work.\n"
)

_DEV_CONTEXT_SH = """#!/usr/bin/env bash
set -euo pipefail

json_escape() {
  local val="${1-}"
  val="${val//\\\\/\\\\\\\\}"
  val="${val//\\"/\\\\\\"}"
  val="${val//$'\\n'/\\\\n}"
  printf '%s' "$val"
}

if git_root="$(git rev-parse --show-toplevel 2>/dev/null)"; then
  is_git_repo=true
else
  git_root="$(pwd)"
  is_git_repo=false
fi

remote="$(git -C "$git_root" remote get-url origin 2>/dev/null || true)"
if [[ -n "$remote" ]]; then
  repo="${remote##*/}"
  [[ "$repo" == "$remote" ]] && repo="${remote##*:}"
  repo="${repo%.git}"
  source_kind="origin"
else
  repo="$(basename "$git_root")"
  source_kind="git-root"
fi

branch="$(git -C "$git_root" branch --show-current 2>/dev/null || true)"
commit="$(git -C "$git_root" rev-parse --verify HEAD 2>/dev/null || true)"
dev_name="$(git -C "$git_root" config --get user.name 2>/dev/null || whoami)"
dev_email="$(git -C "$git_root" config --get user.email 2>/dev/null || true)"
now_utc="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"

cat <<EOF
{
  "repository": "$(json_escape "$repo")",
  "repository_source": "$source_kind",
  "is_git_repository": $is_git_repo,
  "branch": "$(json_escape "$branch")",
  "commit": "$(json_escape "$commit")",
  "developer_id": "$(json_escape "$dev_name")",
  "developer_email": "$(json_escape "$dev_email")",
  "created_at": "$now_utc"
}
EOF
"""


def _git_out(cwd: Path, *args: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        return proc.stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return None


def _parse_repo_from_remote(remote: str) -> str:
    cleaned = remote.rstrip("/")
    tail = cleaned.rsplit("/", 1)[-1]
    if tail == cleaned and ":" in cleaned:
        tail = cleaned.rsplit(":", 1)[-1]
    return tail[:-4] if tail.endswith(".git") else tail


def collect_git_context(target_dir: Path) -> dict[str, object]:
    resolved = target_dir.expanduser().resolve()
    git_top = _git_out(resolved, "rev-parse", "--show-toplevel")
    if git_top:
        root = Path(git_top)
        is_git = True
    else:
        root = resolved
        is_git = False

    remote = _git_out(root, "remote", "get-url", "origin") if is_git else None
    if remote:
        repo = _parse_repo_from_remote(remote)
        source_kind = "origin"
    else:
        repo = root.name
        source_kind = "git-root" if is_git else "directory"

    branch = (_git_out(root, "branch", "--show-current") or "") if is_git else ""
    commit = (_git_out(root, "rev-parse", "--verify", "HEAD") or "") if is_git else ""
    dev_name = (_git_out(root, "config", "--get", "user.name") if is_git else None) or getpass.getuser()
    dev_email = (_git_out(root, "config", "--get", "user.email") or "") if is_git else ""

    return {
        "repository": repo,
        "repository_source": source_kind,
        "is_git_repository": is_git,
        "branch": branch,
        "commit": commit,
        "developer_id": dev_name,
        "developer_email": dev_email,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def _detect_commands(target_dir: Path, lang: Lang) -> list[str]:
    cmds: list[str] = []
    if (target_dir / "pom.xml").is_file():
        cmds.append(
            tr(
                lang,
                "- `mvn clean verify` — 编译全部模块并执行单元测试。",
                "- `mvn clean verify` — compile all modules and run unit tests.",
            )
        )
    elif (target_dir / "build.gradle").is_file() or (target_dir / "build.gradle.kts").is_file():
        cmds.append(
            tr(
                lang,
                "- `./gradlew test` — 编译并运行单元测试。",
                "- `./gradlew test` — build and run unit tests.",
            )
        )
    if (target_dir / "pyproject.toml").is_file() or (target_dir / "requirements.txt").is_file():
        cmds.append(
            tr(
                lang,
                "- `pytest` — 运行 Python 测试用例。",
                "- `pytest` — run Python test suites.",
            )
        )
    if (target_dir / "package.json").is_file():
        cmds.append(
            tr(
                lang,
                "- `npm test` / `npm run build` — 运行前端或 Node 测试与构建。",
                "- `npm test` / `npm run build` — run Node/frontend tests and build.",
            )
        )
    if (target_dir / "go.mod").is_file():
        cmds.append(
            tr(
                lang,
                "- `go test ./...` — 运行全部 Go 包测试。",
                "- `go test ./...` — run tests across all Go packages.",
            )
        )
    if (target_dir / "Cargo.toml").is_file():
        cmds.append(
            tr(
                lang,
                "- `cargo test` — 编译并运行 Rust 测试。",
                "- `cargo test` — compile and run Rust tests.",
            )
        )
    if not cmds:
        cmds.append(
            tr(
                lang,
                "- 在此补充本项目的编译、代码检查与单测命令。",
                "- Document project build, lint, and test commands here.",
            )
        )
    return cmds


def _render_agents_md(repo_name: str, target_dir: Path, lang: Lang) -> str:
    cmd_lines = "\n".join(_detect_commands(target_dir, lang))
    if lang == "zh":
        return (
            f"# 仓库研发指引 (AGENTS.md)\n\n"
            f"- **Repository**: `{repo_name}`\n\n"
            f"## 构建与验证命令\n"
            f"{cmd_lines}\n\n"
            f"## 编码与安全规约\n"
            f"- 遵循现有模块职责与目录边界，核心逻辑变更需同步补充回归单测。\n"
            f"- 严禁提交密钥、Token、账号密码或生产私网凭据。\n\n"
            f"{_AGENT_HOOK}"
        )
    return (
        f"# Repository Guidelines (AGENTS.md)\n\n"
        f"- **Repository**: `{repo_name}`\n\n"
        f"## Build & Verification Commands\n"
        f"{cmd_lines}\n\n"
        f"## Coding & Safety Conventions\n"
        f"- Respect existing module boundaries and add regression tests for behavior changes.\n"
        f"- Never commit credentials, private keys, tokens, or production secrets.\n\n"
        f"{_AGENT_HOOK}"
    )


def _render_ai_context(lang: Lang) -> str:
    if lang == "zh":
        return (
            "## 本地文档按需加载规则\n\n"
            "- 修改代码、单测或配置前，优先查看 `docs/development/conventions.md`（若存在）。\n"
            "- **按需加载**：禁止递归预读整个 `docs/` 目录，仅按当前任务类型读取相关文档。\n"
            "- 若静态文档与当前真实代码实现不一致，明确指出差异并以已验证代码为准。\n\n"
            "## 文档目录映射\n\n"
            "- **架构边界**：`docs/architecture/`\n"
            "- **架构决策 (ADR)**：`docs/adr/`\n"
            "- **开发规约**：`docs/development/conventions.md`\n"
            "- **长周期任务追踪**：`docs/tasks/`\n"
        )
    return (
        "## Working Context\n\n"
        "- Read and follow `docs/development/conventions.md` (if present) before changing code, tests, or config.\n"
        "- **On-Demand Loading**: Do not preload or recursively read `docs/`; load only files relevant to the current task.\n"
        "- Report material differences between documentation and verified implementation.\n\n"
        "## Deterministic Documentation Map\n\n"
        "- **Architecture**: consult `docs/architecture/` for module boundaries and system design.\n"
        "- **Architecture Decisions (ADR)**: consult `docs/adr/` for technical decisions.\n"
        "- **Development Conventions**: `docs/development/conventions.md`\n"
        "- **Long-Running Tasks**: consult `docs/tasks/` for multi-session work.\n"
    )


def _render_memory_policy(repo_name: str, lang: Lang) -> str:
    if lang == "zh":
        return (
            "# 研发记忆读写策略（轻量化与内联锚点校验）\n\n"
            "## 1. 适用范围与按需原则\n"
            "通过 MCP 记忆服务沉淀可复用的排障经验、高频踩坑、已验证方案与跨会话任务上下文；严禁全量预加载记忆库。\n\n"
            "## 2. 代码锚点（Code Anchors）\n"
            "每篇技术笔记在 YAML 头绑定轻量级代码锚点（约 70 Tokens，省去多轮全仓盲搜）：\n"
            f"- `repository`: 当前仓库标识（默认 `{repo_name}`，写入时可执行 `.ai/scripts/get-developer-context.sh` 获取精确 Git 元数据）。\n"
            "- `commit`: 验证该结论时的 Git Commit SHA。\n"
            "- `code_paths`: 关联的核心源码相对路径列表。\n"
            "- `code_symbols`: 关联的核心 `类名#方法名` 或错误码/配置常量列表。\n\n"
            "## 3. 按需检索与内联漂移核验 (`memory-continue`)\n"
            f"1. 按仓库过滤检索：`search_notes(project=\"main\", query=\"...\", metadata_filters={{\"repository\": \"{repo_name}\"}})`。\n"
            "2. **直达源码内联核验**：读回笔记后直接打开 `code_paths` 中的文件并顺手检查 `code_symbols` 是否完好：\n"
            "   - **CLEAN / MODIFIED_SAFE**：核心符号仍在，直接复用 `## Playbook` 中的 `[probe]` 诊断步骤。\n"
            "   - **DRIFTED (`stale`)**：目标文件或符号已重构，结合最新源码与 `[verify]` 单测复核后原地更新锚点。\n\n"
            "## 4. 查重合成、Playbook 与四态闭环 (`memory-capture` / `memory-notes`)\n"
            "写入前先按错误码或模块症状 `search_notes` 查重：\n"
            "- **已有同主题笔记**：用 `edit_note` 或 `write_note(overwrite=True)` 原地合并更新并刷新 `commit`。\n"
            f"- **无匹配笔记**：在 `projects/{repo_name}/<memory_type>/`（`incident` | `debugging` | `solution` | `pitfall` | `practice` | `task-context`）下新建。\n\n"
            "### 可执行 `## Playbook` 规范\n"
            "- `- [probe] ...`：只读诊断探针（日志检索表达式或参数化只读 SQL）。\n"
            "- `- [verify] ...`：精准回归单测或验证命令。\n\n"
            "### 四态生命周期 (`status`)\n"
            "- `draft`（排查草稿） -> `verified`（已验证并绑定代码锚点） -> `stale`（重构漂移待复核） / `promoted`（沉淀入 Git ADR 或开发规约）。\n"
        )
    return (
        "# Engineering Memory Policy (Lightweight & Zero-Extra-Turn)\n\n"
        "## 1. Scope & Lightweight Principle\n"
        "Use MCP Memory for durable engineering experience (troubleshooting, pitfalls, verified solutions, and cross-session task context). Retrieve relevant knowledge on demand and never preload the entire memory store.\n\n"
        "## 2. Code Anchors & Inline Verification\n"
        "Every technical note binds **Code Anchors** in its frontmatter (~70 tokens total, saving 3-5 full-repo search turns):\n"
        f"- `repository`: Target repository name (default `{repo_name}`; run `.ai/scripts/get-developer-context.sh` when exact Git commit/branch provenance is needed on write).\n"
        "- `commit`: Git commit SHA at which the note was verified.\n"
        "- `code_paths`: Core relative source file paths.\n"
        "- `code_symbols`: Core `ClassName#methodName` or error/config constants.\n\n"
        "## 3. Retrieval & Inline Drift Check (`memory-continue`)\n"
        f"1. Query current repository notes via `search_notes(project=\"main\", query=\"...\", metadata_filters={{\"repository\": \"{repo_name}\"}})`.\n"
        "2. **Inline Drift Check**: Directly open the source files listed in `code_paths` and check whether `code_symbols` remain intact:\n"
        "   - **CLEAN / MODIFIED_SAFE**: Target files and `code_symbols` are intact; reuse `## Playbook` (`[probe]`).\n"
        "   - **DRIFTED (`stale`)**: File or symbol was refactored; inspect current source code, run `## Playbook` (`[verify]`), and re-anchor the note.\n\n"
        "## 4. Deduplication, Playbook & 4-State Lifecycle (`memory-capture` / `memory-notes`)\n"
        "Before creating a note, search by error identifiers and module symptoms:\n"
        "- **Match found**: synthesize into the existing note via `edit_note` / `write_note(overwrite=True)` and refresh `commit`.\n"
        f"- **No match**: create a structured note under `projects/{repo_name}/<memory_type>/` (`incident` | `debugging` | `solution` | `pitfall` | `practice` | `task-context`).\n\n"
        "### Executable `## Playbook` Section\n"
        "- `- [probe] ...`: Read-only diagnostic queries (log search expressions or parameterized read-only SQL).\n"
        "- `- [verify] ...`: Targeted unit/integration test commands.\n\n"
        "### 4-State Living Memory Lifecycle (`status`)\n"
        "- `draft` -> `verified` (anchored to `commit` + `code_paths` + `code_symbols`) -> `stale` (drifted after refactor) / `promoted` (promoted into Git `docs/adr/` or `docs/development/`).\n"
    )


def _render_skills(repo_name: str, lang: Lang) -> dict[str, str]:
    if lang == "zh":
        return {
            "memory-continue": (
                "---\n"
                "name: memory-continue\n"
                "description: \"按需混合检索当前仓库研发笔记，直达 code_paths 内联核对 code_symbols，并复用 Playbook 诊断与验证命令。\"\n"
                "---\n\n"
                "# Memory Continue（按需检索与内联核验）\n\n"
                f"1. 按仓库过滤检索：`search_notes(project=\"main\", query=\"<错误码/类名/主题>\", metadata_filters={{\"repository\": \"{repo_name}\"}})`。\n"
                "2. 读取命中笔记（`read_note` / `build_context(depth=2)`）。\n"
                "3. 直接打开笔记 `code_paths` 列出的源码文件并核对 `code_symbols`：\n"
                "   - 符号完好（`CLEAN` / `MODIFIED_SAFE`）：直接参考 `## Playbook` 的 `[probe]` 诊断。\n"
                "   - 符号缺失（`DRIFTED` / `stale`）：结合最新代码与 `[verify]` 单测复核后通过 `memory-capture` 刷新锚点。\n"
            ),
            "memory-capture": (
                "---\n"
                "name: memory-capture\n"
                "description: \"将已验证的排障经验或技术方案查重写入 Basic Memory，或修复重构漂移 (stale) 笔记的代码锚点。\"\n"
                "---\n\n"
                "# Memory Capture（查重合成与自愈刷新）\n\n"
                f"1. 先查重：`search_notes(project=\"main\", query=\"<主题>\", metadata_filters={{\"repository\": \"{repo_name}\"}})`。\n"
                "2. 需要精确 Git Commit 时执行 `.ai/scripts/get-developer-context.sh`。\n"
                "3. 原地合成或新建：\n"
                "   - 已有同主题或 `stale` 笔记：原地更新结论，刷新 `commit`、`code_paths`、`code_symbols` 并将 `status` 设为 `verified`。\n"
                f"   - 新主题：归档至 `projects/{repo_name}/<memory_type>/`（`incident` | `debugging` | `solution` | `pitfall` | `practice` | `task-context`）。\n"
            ),
            "memory-notes": (
                "---\n"
                "name: memory-notes\n"
                "description: \"编写包含 YAML 代码锚点 (commit, code_paths, code_symbols)、Observations、Playbook 与 Relations 的标准研发笔记。\"\n"
                "---\n\n"
                "# 标准活体研发笔记结构\n\n"
                f"位于 `projects/{repo_name}/<memory_type>/` 下的笔记包含四部分：\n"
                "1. **Frontmatter 与代码锚点**：`title`, `repository`, `memory_type`, `status` (`draft` | `verified` | `stale` | `promoted`), `commit`, `code_paths`, `code_symbols`, `tags`。\n"
                "2. **Observations**：分类事实条目（`- [root_cause] ...`, `- [decision] ...`, `- [fix] ...`, `- [verification] ...`）。\n"
                "3. **Playbook**：诊断探针（`- [probe] <只读日志/SQL查询>`）与回归命令（`- [verify] <单测命令>`）。\n"
                "4. **Relations**：图谱关联（`- relates_to [[目标笔记标题]]`）。\n"
            ),
        }
    return {
        "memory-continue": (
            "---\n"
            "name: memory-continue\n"
            "description: \"Lightweight on-demand memory retrieval: search repository-scoped notes, jump directly to code_paths to verify code_symbols inline, and reuse Playbook [probe]/[verify] commands.\"\n"
            "---\n\n"
            "# Memory Continue (Zero-Extra-Turn)\n\n"
            f"1. Search repository-scoped notes: `search_notes(project=\"main\", query=\"<error code / class / topic>\", metadata_filters={{\"repository\": \"{repo_name}\"}})`.\n"
            "2. Read matched notes (`read_note` / `build_context(depth=2)`).\n"
            "3. **Jump & Verify Inline**: Open the files in `code_paths` directly and verify `code_symbols`:\n"
            "   - Symbols intact (`CLEAN` / `MODIFIED_SAFE`): Reuse `## Playbook` (`[probe]`) to diagnose.\n"
            "   - Symbols missing (`DRIFTED` / `stale`): Inspect latest code, run `## Playbook` (`[verify]`), and re-anchor via `memory-capture`.\n"
        ),
        "memory-capture": (
            "---\n"
            "name: memory-capture\n"
            "description: \"Synthesize verified findings into Basic Memory, or re-anchor a drifted (stale) note back to verified after running its Playbook.\"\n"
            "---\n\n"
            "# Memory Capture & Self-Healing\n\n"
            f"1. Deduplicate first via `search_notes(project=\"main\", query=\"<topic>\", metadata_filters={{\"repository\": \"{repo_name}\"}})`.\n"
            "2. Resolve exact Git provenance via `.ai/scripts/get-developer-context.sh` when ready to persist.\n"
            "3. **Synthesize or Re-anchor**:\n"
            "   - Existing or `stale` note: synthesize latest verified logic in place, refresh `commit`, `code_paths`, and `code_symbols`, and set `status: verified`.\n"
            f"   - New topic: store under `projects/{repo_name}/<memory_type>/` (`incident` | `debugging` | `solution` | `pitfall` | `practice` | `task-context`).\n"
        ),
        "memory-notes": (
            "---\n"
            "name: memory-notes\n"
            "description: \"Author verifiable living memory notes with YAML code anchors (commit, code_paths, code_symbols), Observations, Playbook ([probe]/[verify]), and Relations.\"\n"
            "---\n\n"
            "# Living Memory Note Structure\n\n"
            f"Every note under `projects/{repo_name}/<memory_type>/` comprises four sections:\n"
            "1. **Frontmatter & Code Anchors**: `title`, `repository`, `memory_type`, `status` (`draft` | `verified` | `stale` | `promoted`), `commit`, `code_paths`, `code_symbols`, `tags`.\n"
            "2. **Observations**: Atomic categorized facts (`- [root_cause] ...`, `- [decision] ...`, `- [fix] ...`, `- [verification] ...`).\n"
            "3. **Playbook**: Diagnostic probes (`- [probe] <read-only SQL/log query>`) and regression commands (`- [verify] <unit test command>`).\n"
            "4. **Relations**: Directional graph edges (`- relates_to [[Target Note]]`).\n"
        ),
    }


def _write_or_skip(
    path: Path, content: str, *, force: bool, dry_run: bool, executable: bool = False
) -> str:
    existed = path.exists()
    if existed and not force:
        return "SKIPPED"
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        if executable:
            os.chmod(path, 0o755)
    return "UPDATED" if existed else "CREATED"


def _merge_json_mcp(path: Path, entry: dict[str, str], *, dry_run: bool) -> str:
    existed = path.exists()
    data: dict = {}
    if existed:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return "SKIPPED"
    servers = data.setdefault("mcpServers", {})
    if servers.get("basic-memory") == entry:
        return "SKIPPED"
    servers["basic-memory"] = entry
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return "MERGED" if existed else "CREATED"


def _merge_codex_toml(path: Path, mcp_url: str, *, dry_run: bool) -> str:
    block = f'[mcp_servers.basic-memory]\nurl = "{mcp_url}"\n'
    if not path.exists():
        if not dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(block, encoding="utf-8")
        return "CREATED"

    existing = path.read_text(encoding="utf-8")
    section_re = re.compile(r"(?ms)^\[mcp_servers\.basic-memory\]\s*\n.*?(?=^\[|\Z)")
    if section_re.search(existing):
        updated = section_re.sub(block, existing)
        if updated == existing:
            return "SKIPPED"
        if not dry_run:
            path.write_text(updated, encoding="utf-8")
        return "MERGED"

    sep = "" if existing.endswith("\n") else "\n"
    if not dry_run:
        path.write_text(f"{existing}{sep}\n{block}", encoding="utf-8")
    return "MERGED"


def init_workspace(
    target_dir: Path,
    *,
    repo_name: str | None = None,
    mcp_url: str = "http://localhost:8000/mcp",
    clients: set[str] | None = None,
    lang: Lang = "en",
    force: bool = False,
    dry_run: bool = False,
) -> list[tuple[str, Path]]:
    root = target_dir.expanduser().resolve()
    if not dry_run:
        root.mkdir(parents=True, exist_ok=True)

    ctx = collect_git_context(root)
    resolved_repo = (repo_name or str(ctx["repository"])).strip() or root.name
    enabled_clients = clients if clients is not None else {"claude", "codex", "cursor"}
    actions: list[tuple[str, Path]] = []

    # 1. AGENTS.md (create or append hook safely)
    agents_md = root / "AGENTS.md"
    if not agents_md.exists() or force:
        act = _write_or_skip(
            agents_md, _render_agents_md(resolved_repo, root, lang), force=True, dry_run=dry_run
        )
        actions.append((act, agents_md))
    else:
        body = agents_md.read_text(encoding="utf-8")
        if ".ai/MEMORY_POLICY.md" in body:
            actions.append(("SKIPPED", agents_md))
        else:
            if not dry_run:
                sep = "" if body.endswith("\n") else "\n"
                agents_md.write_text(f"{body}{sep}\n{_AGENT_HOOK}", encoding="utf-8")
            actions.append(("MERGED", agents_md))

    # 2. CLAUDE.md
    claude_md = root / "CLAUDE.md"
    if not claude_md.exists() or force:
        act = _write_or_skip(claude_md, "@AGENTS.md\n", force=True, dry_run=dry_run)
        actions.append((act, claude_md))
    else:
        cbody = claude_md.read_text(encoding="utf-8")
        if "@AGENTS.md" in cbody:
            actions.append(("SKIPPED", claude_md))
        else:
            if not dry_run:
                sep = "" if cbody.endswith("\n") else "\n"
                claude_md.write_text(f"{cbody}{sep}@AGENTS.md\n", encoding="utf-8")
            actions.append(("MERGED", claude_md))

    # 3. MCP Client Configurations
    if "claude" in enabled_clients:
        p = root / ".mcp.json"
        actions.append((_merge_json_mcp(p, {"type": "http", "url": mcp_url}, dry_run=dry_run), p))
    if "cursor" in enabled_clients:
        p = root / ".cursor" / "mcp.json"
        actions.append((_merge_json_mcp(p, {"url": mcp_url}, dry_run=dry_run), p))
    if "codex" in enabled_clients:
        p = root / ".codex" / "config.toml"
        actions.append((_merge_codex_toml(p, mcp_url, dry_run=dry_run), p))

    # 4. .ai/ policies & developer provenance script
    ai_ctx = root / ".ai" / "AI_CONTEXT.md"
    actions.append((_write_or_skip(ai_ctx, _render_ai_context(lang), force=force, dry_run=dry_run), ai_ctx))

    mem_pol = root / ".ai" / "MEMORY_POLICY.md"
    actions.append(
        (_write_or_skip(mem_pol, _render_memory_policy(resolved_repo, lang), force=force, dry_run=dry_run), mem_pol)
    )

    dev_sh = root / ".ai" / "scripts" / "get-developer-context.sh"
    actions.append(
        (_write_or_skip(dev_sh, _DEV_CONTEXT_SH, force=force, dry_run=dry_run, executable=True), dev_sh)
    )

    # 5. .agents/skills/
    for skill_name, skill_body in _render_skills(resolved_repo, lang).items():
        sp = root / ".agents" / "skills" / skill_name / "SKILL.md"
        actions.append((_write_or_skip(sp, skill_body, force=force, dry_run=dry_run), sp))

    return actions
