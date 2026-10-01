import os
from pathlib import Path

import pytest

from deerflow.config.paths import Paths, get_paths, resolve_path


def test_paths_default_bot_id(monkeypatch):
    """Test that default bot_id is used and creates the correct structure."""
    base_dir = "/tmp/test-base"
    paths = Paths(base_dir=base_dir)
    assert paths.bot_id == "default"
    assert paths.base_dir == Path(base_dir).resolve() / "default"
    assert paths.memory_file == Path(base_dir).resolve() / "default" / "memory.json"

    # Test global singleton logic
    paths_singleton = get_paths("default")
    assert paths_singleton.bot_id == "default"


def test_paths_custom_bot_id():
    """Test that custom bot_id isolates directories appropriately."""
    base_dir = "/tmp/test-base-custom"
    bot_id = "bot123"
    paths = Paths(bot_id=bot_id, base_dir=base_dir)
    assert paths.bot_id == bot_id
    assert paths.base_dir == Path(base_dir).resolve() / bot_id
    assert paths.memory_file == Path(base_dir).resolve() / bot_id / "memory.json"

    # Thread dir
    thread_dir = paths.thread_dir("thread-456")
    assert thread_dir == Path(base_dir).resolve() / bot_id / "threads" / "thread-456"

    # Agent dir
    agent_dir = paths.agent_dir("test-agent")
    assert agent_dir == Path(base_dir).resolve() / bot_id / "agents" / "test-agent"


def test_cross_tenant_isolation():
    """Test that two paths instances with different bot_ids are completely isolated."""
    base_dir = "/tmp/multitenant"
    bot1_paths = Paths(bot_id="bot1", base_dir=base_dir)
    bot2_paths = Paths(bot_id="bot2", base_dir=base_dir)

    assert bot1_paths.base_dir != bot2_paths.base_dir
    assert bot1_paths.memory_file != bot2_paths.memory_file
    assert bot1_paths.memory_file.parent.name == "bot1"
    assert bot2_paths.memory_file.parent.name == "bot2"

    assert bot1_paths.sandbox_work_dir("thread1") != bot2_paths.sandbox_work_dir("thread1")


def test_global_singleton_caching():
    """Test that get_paths caches per bot_id."""
    paths_default1 = get_paths()
    paths_default2 = get_paths("default")
    assert paths_default1 is paths_default2

    paths_bot1 = get_paths("bot1")
    paths_bot1_cached = get_paths("bot1")
    assert paths_bot1 is paths_bot1_cached

    assert paths_default1 is not paths_bot1


def test_resolve_path_multitenancy(monkeypatch):
    """Test that resolve_path routes to correct isolated paths based on bot_id."""
    bot1_root = get_paths("bot1").base_dir
    default_root = get_paths("default").base_dir

    p1 = resolve_path("some-file.txt", bot_id="bot1")
    p_default = resolve_path("some-file.txt")

    assert p1 == bot1_root / "some-file.txt"
    assert p_default == default_root / "some-file.txt"
