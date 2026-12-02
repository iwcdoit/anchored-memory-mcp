"""Out-of-the-box bilingual (zh / en) CLI for Anchored Memory MCP."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys
from urllib.error import URLError

from . import __version__
from .__main__ import (
    run_all_local,
    run_docs_site,
    run_embedding_server,
    run_memory_server,
    tcp_ping,
)
from .config import CFG, ROOT_DIR
from .drift import DriftReport, parse_note_contract, scan_notes_contracts
from .i18n import Lang, extract_argv_lang, tr
from .scaffold import collect_git_context, init_workspace
from .verify import McpStreamClient, http_get, run_verification


def _resolve_notes_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit.expanduser().resolve()
    if CFG.notes_dir.exists() and any(CFG.notes_dir.rglob("*.md")):
        return CFG.notes_dir
    sample = ROOT_DIR / "examples" / "notes"
    return sample if sample.exists() else CFG.notes_dir


def _action_label(action: str, lang: Lang) -> str:
    if lang == "zh":
        mapping = {
            "CREATED": "新建",
            "UPDATED": "更新",
            "MERGED": "合并",
            "SKIPPED": "跳过",
        }
        return mapping.get(action, action)
    return action


def _cmd_init(args: argparse.Namespace, lang: Lang) -> None:
    target = Path(args.target_dir).expanduser().resolve()
    raw_clients = {c.strip().lower() for c in args.clients.split(",") if c.strip()}
    valid = {"claude", "codex", "cursor"}
    unknown = raw_clients - valid
    if unknown:
        raise SystemExit(
            tr(
                lang,
                f"不支持的客户端类型: {', '.join(sorted(unknown))}（可选: claude,codex,cursor）",
                f"Unsupported client(s): {', '.join(sorted(unknown))} (expected: claude,codex,cursor)",
            )
        )

    actions = init_workspace(
        target,
        repo_name=args.repo,
        mcp_url=args.mcp_url,
        clients=raw_clients,
        lang=lang,
        force=args.force,
        dry_run=args.dry_run,
    )

    header = tr(
        lang,
        f"{'[预演] ' if args.dry_run else ''}已完成仓库接入初始化: {target}",
        f"{'[DRY-RUN] ' if args.dry_run else ''}Workspace initialized: {target}",
    )
    print(header)
    for act, path in actions:
        rel = path.relative_to(target) if path.is_relative_to(target) else path
        print(f"  [{_action_label(act, lang):^7}] {rel}")

    print(
        tr(
            lang,
            f"\n下一步：确保记忆服务运行在 {args.mcp_url}（可执行 `anchored-memory status` 检查，或 `docker compose up -d` 启动）。",
            f"\nNext: ensure the MCP server is reachable at {args.mcp_url} (check via `anchored-memory status` or start via `docker compose up -d`).",
        )
    )


def _cmd_status(args: argparse.Namespace, lang: Lang) -> None:
    status_data: dict[str, object] = {}

    # 1. MCP Server
    mcp_ok = False
    mcp_tools = 0
    try:
        with McpStreamClient(args.mcp_url, timeout=2.5) as client:
            mcp_tools = len(client.request("tools/list").get("tools", []))
            mcp_ok = True
    except (OSError, URLError, RuntimeError, ValueError):
        mcp_ok = False
    status_data["mcp"] = {"online": mcp_ok, "url": args.mcp_url, "tools": mcp_tools}

    # 2. Embedding Service
    embed_ok = False
    embed_info: dict = {}
    try:
        embed_info = json.loads(http_get(args.embed_url, timeout=2.5).decode("utf-8"))
        embed_ok = embed_info.get("status") == "ok"
    except (OSError, URLError, ValueError):
        embed_ok = False
    status_data["embedding"] = {"online": embed_ok, "url": args.embed_url, **embed_info}

    # 3. MkDocs UI
    site_ok = False
    try:
        http_get(args.site_url, timeout=2.5)
        site_ok = True
    except (OSError, URLError):
        site_ok = False
    status_data["site"] = {"online": site_ok, "url": args.site_url}

    # 4. Notes Store
    notes_root = _resolve_notes_dir(args.notes_dir)
    note_count = sum(1 for p in notes_root.rglob("*.md") if p.name != "index.md") if notes_root.exists() else 0
    status_data["notes"] = {"path": str(notes_root), "count": note_count}

    if args.json:
        print(json.dumps(status_data, ensure_ascii=False, indent=2))
        return

    on_txt = tr(lang, "运行中", "ONLINE")
    off_txt = tr(lang, "未启动", "OFFLINE")
    print(tr(lang, "Anchored Memory 服务状态:", "Anchored Memory Service Status:"))
    print(
        f"  MCP       : [{on_txt if mcp_ok else off_txt}] {args.mcp_url}"
        + (f" ({mcp_tools} tools)" if mcp_ok else "")
    )
    model_desc = (
        f" ({embed_info.get('model')}, {embed_info.get('dimensions')}d)"
        if embed_ok and embed_info.get("model")
        else ""
    )
    print(f"  Embedding : [{on_txt if embed_ok else off_txt}] {args.embed_url}{model_desc}")
    print(f"  MkDocs UI : [{on_txt if site_ok else off_txt}] {args.site_url}")
    print(
        tr(
            lang,
            f"  本地笔记库: {notes_root}（共 {note_count} 篇笔记）",
            f"  Notes Dir : {notes_root} ({note_count} notes)",
        )
    )


def _offline_search(notes_root: Path, query: str, repo_filter: str | None, limit: int) -> list[dict]:
    tokens = [tok.lower() for tok in query.split() if tok.strip()]
    results: list[dict] = []
    if not notes_root.exists():
        return results
    for md_path in sorted(notes_root.rglob("*.md")):
        if md_path.name == "index.md":
            continue
        contract = parse_note_contract(md_path)
        if repo_filter and contract.repository != repo_filter:
            continue
        body = md_path.read_text(encoding="utf-8", errors="ignore")
        lower_body = body.lower()
        matched = sum(1 for tok in tokens if tok in lower_body) if tokens else 1
        if tokens and matched == 0 and query.lower() not in lower_body:
            continue
        rel = md_path.relative_to(notes_root).as_posix()
        results.append({
            "title": contract.title or md_path.stem,
            "file_path": rel,
            "repository": contract.repository,
            "memory_type": contract.memory_type,
            "status": contract.status,
            "matched_tokens": matched,
        })
    results.sort(key=lambda r: int(r["matched_tokens"]), reverse=True)
    return results[:limit]


def _cmd_search(args: argparse.Namespace, lang: Lang) -> None:
    if args.offline:
        notes_root = _resolve_notes_dir(args.notes_dir)
        hits = _offline_search(notes_root, args.query, args.repo, args.limit)
        if args.json:
            print(json.dumps({"mode": "offline", "results": hits}, ensure_ascii=False, indent=2))
            return
        if not hits:
            print(tr(lang, "未找到匹配的本地笔记。", "No matching local notes found."))
            return
        print(tr(lang, f"离线命中 {len(hits)} 篇本地笔记 ({notes_root}):", f"Matched {len(hits)} local note(s) ({notes_root}):"))
        for idx, item in enumerate(hits, 1):
            meta = " | ".join(filter(None, [item.get("repository"), item.get("memory_type"), item.get("status")]))
            print(f"  {idx}. {item['title']}  ({item['file_path']})" + (f"  [{meta}]" if meta else ""))
        return

    filters = {"repository": args.repo} if args.repo else None
    try:
        with McpStreamClient(args.mcp_url, timeout=10.0) as client:
            call_kwargs: dict[str, object] = {
                "project": "main",
                "query": args.query,
                "search_type": args.mode,
                "page_size": args.limit,
                "output_format": "json",
            }
            if filters:
                call_kwargs["metadata_filters"] = filters
            res = client.call_tool("search_notes", **call_kwargs)
    except (OSError, URLError, RuntimeError) as exc:
        raise SystemExit(
            tr(
                lang,
                f"无法连接 MCP 服务 ({args.mcp_url}): {exc}\n提示：请先运行 `anchored-memory up` / `docker compose up -d`，或添加 `--offline` 直接检索本地 Markdown 笔记。",
                f"Cannot reach MCP server ({args.mcp_url}): {exc}\nHint: start the server with `anchored-memory up` / `docker compose up -d`, or pass `--offline` to search local Markdown files.",
            )
        ) from exc

    hits = res.get("results", [])[: args.limit] if isinstance(res, dict) else []
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    if not hits:
        print(tr(lang, "未检索到相关笔记。", "No matching notes found."))
        return

    print(
        tr(
            lang,
            f"检索模式 [{args.mode}] 命中 {len(hits)} 条结果:",
            f"Search [{args.mode}] returned {len(hits)} result(s):",
        )
    )
    for idx, item in enumerate(hits, 1):
        title = item.get("title") or item.get("permalink") or "-"
        permalink = item.get("permalink") or item.get("file_path") or ""
        score = item.get("score")
        score_str = f" (score={score:.4f})" if isinstance(score, (int, float)) else ""
        print(f"  {idx}. {title}{score_str}")
        if permalink:
            print(f"     id: {permalink}")


def _cmd_read(args: argparse.Namespace, lang: Lang) -> None:
    if args.offline:
        notes_root = _resolve_notes_dir(args.notes_dir)
        target_q = args.identifier.strip().lower()
        for md_path in sorted(notes_root.rglob("*.md")):
            rel = md_path.relative_to(notes_root).as_posix()
            contract = parse_note_contract(md_path)
            candidates = {
                rel.lower(),
                rel.removesuffix(".md").lower(),
                md_path.stem.lower(),
                contract.title.lower(),
            }
            if target_q in candidates or any(target_q in c for c in candidates if target_q):
                text = md_path.read_text(encoding="utf-8")
                if args.json:
                    print(json.dumps({"file_path": rel, "content": text}, ensure_ascii=False, indent=2))
                else:
                    print(text, end="" if text.endswith("\n") else "\n")
                return
        raise SystemExit(tr(lang, f"未找到本地笔记: {args.identifier}", f"Local note not found: {args.identifier}"))

    try:
        with McpStreamClient(args.mcp_url, timeout=10.0) as client:
            res = client.call_tool("read_note", project="main", identifier=args.identifier)
    except (OSError, URLError, RuntimeError) as exc:
        raise SystemExit(
            tr(
                lang,
                f"读取失败 ({args.mcp_url}): {exc}\n提示：可添加 `--offline` 直接读取本地 Markdown 笔记。",
                f"Failed to read note ({args.mcp_url}): {exc}\nHint: pass `--offline` to read directly from local Markdown files.",
            )
        ) from exc

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif isinstance(res, dict):
        content = res.get("content") or json.dumps(res, ensure_ascii=False, indent=2)
        print(content)
    else:
        print(res)


def _print_drift_table(reports: list[DriftReport], lang: Lang) -> None:
    if not reports:
        print(tr(lang, "未发现可扫描的笔记文件。", "No Markdown notes found to audit."))
        return

    counts = {"CLEAN": 0, "MODIFIED_SAFE": 0, "DRIFTED": 0, "UNANCHORED": 0}
    for rep in reports:
        counts[rep.drift_level] = counts.get(rep.drift_level, 0) + 1

    print(
        tr(
            lang,
            f"代码锚点巡检结果（共 {len(reports)} 篇 | CLEAN={counts['CLEAN']} | MODIFIED_SAFE={counts['MODIFIED_SAFE']} | DRIFTED={counts['DRIFTED']} | UNANCHORED={counts['UNANCHORED']}）:",
            f"Code-Anchor Drift Audit ({len(reports)} notes | CLEAN={counts['CLEAN']} | MODIFIED_SAFE={counts['MODIFIED_SAFE']} | DRIFTED={counts['DRIFTED']} | UNANCHORED={counts['UNANCHORED']}):",
        )
    )
    for rep in reports:
        pb_count = len(rep.probes) + len(rep.verifications)
        repo_tag = f"repo={rep.repository}" if rep.repository else "repo=-"
        print(f"  [{rep.drift_level:<13}] {rep.title or Path(rep.note_path).name} ({repo_tag}, status={rep.status or '-'}, playbook={pb_count})")
        if rep.missing_paths:
            print(
                tr(
                    lang,
                    f"                  缺失路径: {', '.join(rep.missing_paths)}",
                    f"                  missing_paths: {', '.join(rep.missing_paths)}",
                )
            )
        if rep.missing_symbols:
            print(
                tr(
                    lang,
                    f"                  缺失符号: {', '.join(rep.missing_symbols)}",
                    f"                  missing_symbols: {', '.join(rep.missing_symbols)}",
                )
            )
        if rep.modified_paths:
            print(
                tr(
                    lang,
                    f"                  源码变更(符号完好): {', '.join(rep.modified_paths)}",
                    f"                  modified_paths(symbols intact): {', '.join(rep.modified_paths)}",
                )
            )


def _cmd_drift(args: argparse.Namespace, lang: Lang) -> None:
    notes_root = _resolve_notes_dir(args.notes_dir)
    repo_dir = Path(args.repo_dir).expanduser().resolve() if args.repo_dir else None
    reports = scan_notes_contracts(notes_root, repo_dir)
    if args.repo:
        reports = [r for r in reports if r.repository == args.repo]

    if args.json:
        print(json.dumps([asdict(r) for r in reports], ensure_ascii=False, indent=2))
    else:
        _print_drift_table(reports, lang)

    for rep in reports:
        if args.require_contract and (rep.drift_level == "UNANCHORED" or not (rep.probes or rep.verifications)):
            raise SystemExit(
                tr(
                    lang,
                    f"[未通过] 笔记 '{rep.title}' 缺少代码锚点或 Playbook: {rep.note_path}",
                    f"[FAIL] Note '{rep.title}' is missing Code Anchors or Playbook: {rep.note_path}",
                )
            )
    if args.fail_on_drift and any(r.drift_level == "DRIFTED" for r in reports):
        raise SystemExit(
            tr(
                lang,
                "[未通过] 检测到 DRIFTED（高危漂移）笔记，请复核源码并更新锚点。",
                "[FAIL] Detected DRIFTED note(s); please re-verify source code and refresh anchors.",
            )
        )


def _cmd_up(args: argparse.Namespace, lang: Lang) -> None:
    if args.docker:
        cmd = ["docker", "compose", "up", "--build", "-d"]
        print(tr(lang, f"正在通过 Docker Compose 启动服务: {' '.join(cmd)}", f"Starting stack via Docker Compose: {' '.join(cmd)}"))
        subprocess.run(cmd, cwd=ROOT_DIR, check=True)
        return
    run_all_local(
        args.mcp_port,
        args.embedding_port,
        args.site_port,
        args.startup_timeout,
        embed_lang=args.embed_lang,
        lang=lang,
    )


def build_parser(lang: Lang) -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--lang",
        choices=["zh", "en"],
        default=lang,
        help=tr(lang, "界面与生成模板语言 (zh / en)", "CLI output and scaffold template language (zh / en)"),
    )

    epilog = tr(
        lang,
        "常用示例:\n"
        "  anchored-memory init . --lang zh                  # 一键在当前业务仓库初始化 AGENTS.md / .ai / MCP 配置\n"
        "  anchored-memory status                            # 查看 MCP、向量服务、知识站与本地笔记状态\n"
        "  anchored-memory search \"ERR_ACCOUNT_LOCK_TIMEOUT\" # 终端混合检索研发笔记（加 --offline 可纯本地扫描）\n"
        "  anchored-memory drift --repo-dir .                # 比对当前业务仓库源码，巡检笔记代码锚点是否漂移\n"
        "  anchored-memory up                                # 本机免 Docker 一键启动三合一服务",
        "Examples:\n"
        "  anchored-memory init . --lang en                  # Scaffold AGENTS.md, .ai/, Skills & MCP configs in repo\n"
        "  anchored-memory status                            # Check MCP, Embedding, MkDocs UI & local notes status\n"
        "  anchored-memory search \"ERR_ACCOUNT_LOCK_TIMEOUT\" # Hybrid search from terminal (pass --offline without server)\n"
        "  anchored-memory drift --repo-dir .                # Audit notes against source repo for Code-Anchor drift\n"
        "  anchored-memory up --embed-lang en                # Start local Embedding + MCP + MkDocs stack without Docker",
    )

    parser = argparse.ArgumentParser(
        prog="anchored-memory",
        parents=[common],
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=tr(
            lang,
            "Anchored Memory MCP — 基于代码锚点的多工具协同 AI 研发记忆 CLI (别名: cmem)",
            "Anchored Memory MCP — Code-anchored engineering memory CLI for AI Coding agents (alias: cmem)",
        ),
        epilog=epilog,
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    # 1. init
    p_init = sub.add_parser(
        "init",
        parents=[common],
        help=tr(lang, "一键在业务仓库生成/合并 AGENTS.md、.ai 规范与 MCP 配置", "Scaffold or merge AGENTS.md, .ai/ rules, Skills & MCP client configs"),
    )
    p_init.add_argument("target_dir", nargs="?", default=".", help=tr(lang, "目标业务仓库目录（默认当前目录）", "Target workspace directory (default: current dir)"))
    p_init.add_argument("--repo", default=None, help=tr(lang, "指定仓库标识名（默认自动从 Git 远端或目录名识别）", "Override repository identifier (default: auto-detect from Git)"))
    p_init.add_argument("--mcp-url", default=f"http://localhost:{CFG.mcp_port}/mcp", help=tr(lang, "MCP 服务端地址", "MCP Streamable HTTP endpoint URL"))
    p_init.add_argument("--clients", default="claude,codex,cursor", help=tr(lang, "要生成的客户端配置，逗号分隔 (claude,codex,cursor)", "Comma-separated client configs to configure (claude,codex,cursor)"))
    p_init.add_argument("--force", action="store_true", help=tr(lang, "覆盖已存在的 .ai 与 Skills 模板文件", "Overwrite existing .ai/ and Skills files"))
    p_init.add_argument("--dry-run", action="store_true", help=tr(lang, "仅预览将要创建或合并的文件，不实际落盘", "Preview file operations without writing to disk"))

    # 2. status
    p_status = sub.add_parser(
        "status",
        parents=[common],
        help=tr(lang, "检查 MCP、向量服务、MkDocs 知识站及本地笔记库状态", "Check health of MCP, Embedding, MkDocs UI, and local notes"),
    )
    p_status.add_argument("--mcp-url", default=f"http://localhost:{CFG.mcp_port}/mcp")
    p_status.add_argument("--embed-url", default=f"http://localhost:{CFG.embed_port}/healthz")
    p_status.add_argument("--site-url", default=f"http://localhost:{CFG.site_port}/")
    p_status.add_argument("--notes-dir", type=Path, default=None)
    p_status.add_argument("--json", action="store_true", help=tr(lang, "输出 JSON 格式", "Output raw JSON"))

    # 3. search
    p_search = sub.add_parser(
        "search",
        parents=[common],
        help=tr(lang, "从终端检索研发笔记（支持混合检索与离线本地扫描）", "Search engineering notes (MCP hybrid/text/vector or --offline)"),
    )
    p_search.add_argument("query", help=tr(lang, "查询关键词、错误码或问题描述", "Keywords, error code, or natural language query"))
    p_search.add_argument("--repo", default=None, help=tr(lang, "按 repository 元数据过滤", "Filter by repository metadata"))
    p_search.add_argument("--mode", choices=["hybrid", "text", "vector"], default="hybrid", help=tr(lang, "检索模式 (默认: hybrid)", "Retrieval mode (default: hybrid)"))
    p_search.add_argument("--limit", type=int, default=5, help=tr(lang, "最大返回条数 (默认: 5)", "Max results to return (default: 5)"))
    p_search.add_argument("--mcp-url", default=f"http://localhost:{CFG.mcp_port}/mcp")
    p_search.add_argument("--notes-dir", type=Path, default=None)
    p_search.add_argument("--offline", action="store_true", help=tr(lang, "免服务端直接扫描本地 Markdown 笔记目录", "Scan local Markdown files directly without MCP server"))
    p_search.add_argument("--json", action="store_true", help=tr(lang, "输出 JSON 格式", "Output raw JSON"))

    # 4. read
    p_read = sub.add_parser(
        "read",
        parents=[common],
        help=tr(lang, "按标题或 permalink 在终端查看笔记全文", "Read a note by title, permalink, or file path"),
    )
    p_read.add_argument("identifier", help=tr(lang, "笔记标题、permalink 或相对路径", "Note title, permalink, or relative file path"))
    p_read.add_argument("--mcp-url", default=f"http://localhost:{CFG.mcp_port}/mcp")
    p_read.add_argument("--notes-dir", type=Path, default=None)
    p_read.add_argument("--offline", action="store_true", help=tr(lang, "免服务端直接读取本地 Markdown 文件", "Read directly from local Markdown files"))
    p_read.add_argument("--json", action="store_true", help=tr(lang, "输出 JSON 格式", "Output raw JSON"))

    # 5. drift
    p_drift = sub.add_parser(
        "drift",
        parents=[common],
        help=tr(lang, "巡检笔记代码锚点三级漂移状态 (CLEAN / MODIFIED_SAFE / DRIFTED)", "Audit notes for 3-tier Code-Anchor drift and Playbooks"),
    )
    p_drift.add_argument("--notes-dir", type=Path, default=None, help=tr(lang, "Markdown 笔记根目录", "Root directory of Markdown notes"))
    p_drift.add_argument("--repo-dir", type=Path, default=None, help=tr(lang, "待比对源码的业务 Git 仓库路径", "Target business Git repository path to check against"))
    p_drift.add_argument("--repo", default=None, help=tr(lang, "仅巡检指定 repository 的笔记", "Only audit notes matching this repository name"))
    p_drift.add_argument("--require-contract", action="store_true", help=tr(lang, "若存在缺失代码锚点或 Playbook 的笔记则返回非零状态码", "Exit non-zero if any note lacks Code Anchors or Playbook"))
    p_drift.add_argument("--fail-on-drift", action="store_true", help=tr(lang, "若检测到 DRIFTED 漂移笔记则返回非零状态码（用于 CI 门禁）", "Exit non-zero if any note is DRIFTED (for CI gates)"))
    p_drift.add_argument("--json", action="store_true", help=tr(lang, "输出 JSON 格式报告", "Output JSON report"))

    # 6. context
    p_ctx = sub.add_parser(
        "context",
        parents=[common],
        help=tr(lang, "跨平台提取目标目录的 Git 仓库、分支、Commit 与开发者信息", "Extract Git repository, branch, commit SHA & developer JSON"),
    )
    p_ctx.add_argument("target_dir", nargs="?", default=".", help=tr(lang, "目标仓库路径（默认当前目录）", "Target repository directory (default: current dir)"))

    # 7. up (and legacy alias 'local')
    for up_name, up_help in (
        ("up", tr(lang, "一键启动本地向量、Basic Memory MCP 与 MkDocs 服务", "Start local Embedding, Basic Memory MCP, and MkDocs stack")),
        ("local", tr(lang, "本机免 Docker 启动全部服务（同 up）", "Alias for 'up' (run all three services locally without Docker)")),
    ):
        p_up = sub.add_parser(up_name, parents=[common], help=up_help)
        p_up.add_argument("--mcp-port", type=int, default=CFG.mcp_port)
        p_up.add_argument("--embedding-port", type=int, default=CFG.embed_port)
        p_up.add_argument("--site-port", type=int, default=CFG.site_port)
        p_up.add_argument("--embed-lang", choices=["zh", "en"], default=None, help=tr(lang, "向量模型语种 (zh: bge-small-zh-v1.5, en: bge-small-en-v1.5)", "Embedding model profile (zh: bge-small-zh-v1.5, en: bge-small-en-v1.5)"))
        p_up.add_argument("--startup-timeout", type=int, default=300)
        p_up.add_argument("--docker", action="store_true", help=tr(lang, "使用 docker compose up --build -d 后台启动", "Launch via 'docker compose up --build -d'"))

    # 8. verify
    p_verify = sub.add_parser(
        "verify",
        parents=[common],
        help=tr(lang, "运行代码锚点契约、混合检索与知识站渲染端到端验证", "Run end-to-end contract, hybrid retrieval, and MkDocs checks"),
    )
    p_verify.add_argument("--mcp-url", default=f"http://localhost:{CFG.mcp_port}/mcp")
    p_verify.add_argument("--site-url", default=f"http://localhost:{CFG.site_port}")
    p_verify.add_argument("--write-check", action="store_true", help=tr(lang, "额外验证写入 -> 读取 -> MkDocs 实时渲染闭环", "Also verify write -> read -> MkDocs live rendering"))

    return parser


def _run_internal_role(argv: list[str]) -> bool:
    """Handle container entrypoint roles (memory / embedding / site / health) cleanly."""
    if not argv or argv[0] not in {"memory", "embedding", "site", "health"}:
        return False
    role = argv[0]
    p = argparse.ArgumentParser(prog=f"python -m coding_memory {role}")
    if role == "health":
        p.add_argument("kind", choices=["http", "tcp"])
        p.add_argument("target")
        p.add_argument("port", nargs="?", type=int)
        ns = p.parse_args(argv[1:])
        if ns.kind == "http":
            http_get(ns.target)
        else:
            tcp_ping(ns.target, int(ns.port))
        return True

    defaults = {"memory": CFG.mcp_port, "embedding": CFG.embed_port, "site": CFG.site_port}
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", type=int, default=defaults[role])
    ns = p.parse_args(argv[1:])
    if role == "memory":
        run_memory_server(ns.host, ns.port)
    elif role == "embedding":
        run_embedding_server(ns.host, ns.port)
    elif role == "site":
        run_docs_site(ns.host, ns.port)
    return True


def main(argv: list[str] | None = None) -> None:
    raw_argv = sys.argv[1:] if argv is None else argv
    if _run_internal_role(raw_argv):
        return
    initial_lang = extract_argv_lang(raw_argv)
    parser = build_parser(initial_lang)
    args = parser.parse_args(raw_argv)
    lang: Lang = args.lang

    if args.command == "init":
        _cmd_init(args, lang)
    elif args.command == "status":
        _cmd_status(args, lang)
    elif args.command == "search":
        _cmd_search(args, lang)
    elif args.command == "read":
        _cmd_read(args, lang)
    elif args.command == "drift":
        _cmd_drift(args, lang)
    elif args.command == "context":
        print(json.dumps(collect_git_context(Path(args.target_dir)), ensure_ascii=False, indent=2))
    elif args.command in {"up", "local"}:
        _cmd_up(args, lang)
    elif args.command == "verify":
        run_verification(args.mcp_url, args.site_url, write_check=args.write_check, lang=lang)


if __name__ == "__main__":
    main()
