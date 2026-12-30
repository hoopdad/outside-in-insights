"""Offline packager for Microsoft Foundry Hosted Agent source bundles.

Stages self-contained source bundles under `hosted/dist/<workflow>/` with a
deterministic SHA256 `manifest.json` ready for Foundry remote_build deployment
(`python_3_14`, dual-protocol `responses` 2.0.0 + `invocations` 2.0.0).

Usage:
    python hosted/build_hosted_packages.py           # Build all 5 bundles
    python hosted/build_hosted_packages.py --check   # Verify templates, entrypoints, and bundles
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

WORKFLOWS: tuple[str, ...] = (
    "news_scout",
    "trusted_site_scout",
    "research_author",
    "feedback_provider",
    "podcast_producer",
    "action_agent",
)

HOSTED_REQUIREMENTS: tuple[str, ...] = (
    "agent-framework-core>=1.0",
    "agent-framework-openai>=1.8.2",
    "aiohttp>=3.13",
    "azure-identity>=1.19",
    "azure-monitor-opentelemetry>=1.8.12",
    "azure-storage-blob>=12.24",
    "httpx>=0.28",
    "pydantic>=2.10",
    "beautifulsoup4>=4.12",
    "certifi>=2025.1",
    "python-pptx>=1.0.2",
    "python-docx>=1.1.2",
    "azure-ai-agentserver-core==2.3.0",
    "azure-ai-agentserver-invocations==1.3.0",
    "azure-ai-agentserver-responses==2.4.0",
)

_DISALLOWED_TEMPLATE_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", "private 10.x IP address"),
    (r"\b192\.168\.\d{1,3}\.\d{1,3}\b", "private 192.168.x IP address"),
    (
        r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
        "hardcoded GUID",
    ),
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _compute_bundle_manifest(bundle_dir: Path, workflow: str) -> dict[str, Any]:
    files: dict[str, str] = {}
    for file_path in sorted(bundle_dir.rglob("*")):
        if not file_path.is_file() or file_path.name == "manifest.json":
            continue
        if "__pycache__" in file_path.parts or file_path.suffix == ".pyc":
            continue
        rel = file_path.relative_to(bundle_dir).as_posix()
        files[rel] = _sha256_file(file_path)

    combined = hashlib.sha256()
    for rel, digest in sorted(files.items()):
        combined.update(f"{rel}:{digest}\n".encode())

    return {
        "workflow": workflow,
        "runtime": "python_3_14",
        "dependency_resolution": "remote_build",
        "protocol": {"protocol": "invocations", "version": "2.0.0"},
        "protocols": [
            {"protocol": "responses", "version": "2.0.0"},
            {"protocol": "invocations", "version": "2.0.0"},
        ],
        "entrypoint": "main.py",
        "bundle_sha256": combined.hexdigest(),
        "files": files,
    }


def _copy_package_tree(src_pkg: Path, dst_pkg: Path) -> None:
    def _ignore(_dir: str, names: list[str]) -> set[str]:
        return {n for n in names if n == "__pycache__" or n.endswith((".pyc", ".pyo"))}

    shutil.copytree(src_pkg, dst_pkg, ignore=_ignore)


def build_all_packages(
    repo_root: Path,
    *,
    dist_dir: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Build self-contained Foundry Hosted Agent bundles for all four workflows."""
    hosted_dir = repo_root / "hosted"
    src_pkg = repo_root / "agents" / "src" / "outside_in_agents"
    entrypoints_dir = hosted_dir / "entrypoints"
    out_root = dist_dir or (hosted_dir / "dist")

    if not src_pkg.is_dir():
        raise FileNotFoundError(f"Package source directory not found: {src_pkg}")

    out_root.mkdir(parents=True, exist_ok=True)
    manifests: dict[str, dict[str, Any]] = {}

    for workflow in WORKFLOWS:
        entrypoint_src = entrypoints_dir / f"{workflow}_main.py"
        if not entrypoint_src.is_file():
            raise FileNotFoundError(f"Missing workflow entrypoint: {entrypoint_src}")

        bundle_dir = out_root / workflow
        if bundle_dir.exists():
            shutil.rmtree(bundle_dir)
        bundle_dir.mkdir(parents=True, exist_ok=True)

        _copy_package_tree(src_pkg, bundle_dir / "outside_in_agents")
        shutil.copy2(entrypoint_src, bundle_dir / "main.py")
        (bundle_dir / "requirements.txt").write_text(
            "\n".join(HOSTED_REQUIREMENTS) + "\n",
            encoding="utf-8",
        )

        manifest = _compute_bundle_manifest(bundle_dir, workflow)
        (bundle_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        manifests[workflow] = manifest

    return manifests


def check_packages(
    repo_root: Path,
    *,
    dist_dir: Path | None = None,
    require_dist: bool = False,
) -> list[str]:
    """Validate hosted template hygiene, entrypoints, and staged bundle SHA256 manifests."""
    errors: list[str] = []
    hosted_dir = repo_root / "hosted"
    template_path = hosted_dir / "azure.yaml.template"
    entrypoints_dir = hosted_dir / "entrypoints"
    out_root = dist_dir or (hosted_dir / "dist")

    if not template_path.is_file():
        errors.append(f"Missing {template_path}")
    else:
        template_text = template_path.read_text(encoding="utf-8")
        for required_token in (
            "remote_build",
            "python_3_14",
            "responses",
            "invocations",
            "2.0.0",
            "${FOUNDRY_PROJECT_ENDPOINT}",
            "${FOUNDRY_PROJECT_NAME}",
            "outside-in-news-scout",
            "outside-in-trusted-site-scout",
            "outside-in-research-author",
            "outside-in-feedback-provider",
            "outside-in-podcast-producer",
            "outside-in-action-agent",
        ):
            if required_token not in template_text:
                errors.append(
                    f"azure.yaml.template missing required token: {required_token}"
                )
        for pattern, label in _DISALLOWED_TEMPLATE_PATTERNS:
            if re.search(pattern, template_text):
                errors.append(f"azure.yaml.template contains disallowed {label}")

    for workflow in WORKFLOWS:
        ep = entrypoints_dir / f"{workflow}_main.py"
        if not ep.is_file():
            errors.append(f"Missing entrypoint: {ep}")

    if out_root.is_dir():
        for workflow in WORKFLOWS:
            bundle_dir = out_root / workflow
            manifest_path = bundle_dir / "manifest.json"
            if not manifest_path.is_file():
                errors.append(f"Missing staged manifest: {manifest_path}")
                continue
            recorded = json.loads(manifest_path.read_text(encoding="utf-8"))
            recomputed = _compute_bundle_manifest(bundle_dir, workflow)
            if recorded.get("bundle_sha256") != recomputed["bundle_sha256"]:
                errors.append(
                    f"SHA256 mismatch for staged bundle '{workflow}': "
                    f"manifest={recorded.get('bundle_sha256')} actual={recomputed['bundle_sha256']}"
                )
    elif require_dist:
        errors.append(f"Staged dist directory does not exist: {out_root}")

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build or verify Outside-in Insights Foundry Hosted Agent bundles."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify azure.yaml.template, entrypoints, and any staged SHA256 manifests without rebuilding.",
    )
    parser.add_argument(
        "--require-dist",
        action="store_true",
        help="When used with --check, fail if hosted/dist/ has not been built yet.",
    )
    parser.add_argument(
        "--dist-dir",
        type=Path,
        default=None,
        help="Optional output directory override (defaults to hosted/dist).",
    )
    args = parser.parse_args(argv)
    repo_root = Path(__file__).resolve().parent.parent

    if args.check:
        errors = check_packages(
            repo_root, dist_dir=args.dist_dir, require_dist=args.require_dist
        )
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print("OK: hosted template, entrypoints, and manifests verified.")
        return 0

    manifests = build_all_packages(repo_root, dist_dir=args.dist_dir)
    for workflow, manifest in manifests.items():
        print(
            f"Staged {workflow}: {len(manifest['files'])} files, "
            f"sha256={manifest['bundle_sha256'][:16]}..."
        )
    errors = check_packages(repo_root, dist_dir=args.dist_dir, require_dist=True)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
