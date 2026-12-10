"""Shared pytest fixtures for Outside-in Insights agent tests."""

from __future__ import annotations

import shutil
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
import pytest_asyncio

from outside_in_agents.config import Settings
from outside_in_agents.storage import LocalFileStorageRepository

_TEST_SCRATCH_ROOT = Path(__file__).resolve().parent.parent / ".test-data"


@pytest.fixture
def work_dir() -> Iterator[Path]:
    """Create and clean up an isolated project-local directory for each test."""
    _TEST_SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
    case_dir = _TEST_SCRATCH_ROOT / f"case-{uuid.uuid4().hex[:10]}"
    case_dir.mkdir(parents=True, exist_ok=True)
    try:
        yield case_dir
    finally:
        shutil.rmtree(case_dir, ignore_errors=True)
        try:
            if _TEST_SCRATCH_ROOT.exists() and not any(_TEST_SCRATCH_ROOT.iterdir()):
                _TEST_SCRATCH_ROOT.rmdir()
        except OSError:
            pass


@pytest.fixture
def stub_settings(work_dir: Path) -> Settings:
    return Settings(
        agent_mode="stub",
        storage_mode="local",
        local_data_dir=str(work_dir),
        workflow_backend="local",
        auth_mode="local-cli",
        max_revisions=3,
        unreachable_pause_days=3,
    )


@pytest_asyncio.fixture
async def seeded_storage(stub_settings: Settings) -> AsyncIterator[LocalFileStorageRepository]:
    repo = LocalFileStorageRepository(stub_settings.local_data_dir)
    await repo.ensure_seeded(include_demo_content=True)
    try:
        yield repo
    finally:
        await repo.close()
