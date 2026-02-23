"""Tests for src/cache — SQLiteCache, key helpers, and hit/miss tracking."""

import time

import pytest

from src.cache.keys import (
    key_image_to_id,
    key_query_to_comps,
    key_url_to_parsed,
    namespace_of,
)
from src.cache.sqlite_cache import SQLiteCache


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def cache(tmp_path):
    c = SQLiteCache(str(tmp_path / "test.db"))
    yield c
    c.close()


@pytest.fixture()
def mem_cache():
    c = SQLiteCache(":memory:")
    yield c
    c.close()


# ---------------------------------------------------------------------------
# Basic get / set
# ---------------------------------------------------------------------------

class TestGetSet:
    def test_set_and_get_dict(self, cache):
        cache.set("ns:k1", {"a": 1}, ttl_seconds=60)
        assert cache.get("ns:k1") == {"a": 1}

    def test_set_and_get_list(self, cache):
        cache.set("ns:k2", [1, 2, 3], ttl_seconds=60)
        assert cache.get("ns:k2") == [1, 2, 3]

    def test_set_and_get_string(self, cache):
        cache.set("ns:str", "hello", ttl_seconds=60)
        assert cache.get("ns:str") == "hello"

    def test_set_and_get_number(self, cache):
        cache.set("ns:int", 42, ttl_seconds=60)
        assert cache.get("ns:int") == 42

    def test_set_and_get_float(self, cache):
        cache.set("ns:fl", 3.14, ttl_seconds=60)
        assert cache.get("ns:fl") == pytest.approx(3.14)

    def test_set_and_get_bool(self, cache):
        cache.set("ns:t", True, ttl_seconds=60)
        cache.set("ns:f", False, ttl_seconds=60)
        assert cache.get("ns:t") is True
        assert cache.get("ns:f") is False

    def test_set_and_get_null(self, cache):
        cache.set("ns:null", None, ttl_seconds=60)
        assert cache.get("ns:null") is None

    def test_get_missing_key(self, cache):
        assert cache.get("ns:nonexistent") is None

    def test_overwrite_key(self, cache):
        cache.set("ns:ow", "v1", ttl_seconds=60)
        cache.set("ns:ow", "v2", ttl_seconds=60)
        assert cache.get("ns:ow") == "v2"

    def test_unicode_values(self, cache):
        cache.set("ns:uni", {"name": "café ☕"}, ttl_seconds=60)
        assert cache.get("ns:uni") == {"name": "café ☕"}


# ---------------------------------------------------------------------------
# TTL expiry
# ---------------------------------------------------------------------------

class TestTTL:
    def test_ttl_expires(self, cache):
        cache.set("ns:exp", "gone", ttl_seconds=1)
        assert cache.get("ns:exp") == "gone"
        time.sleep(1.1)
        assert cache.get("ns:exp") is None

    def test_ttl_not_yet_expired(self, cache):
        cache.set("ns:alive", "here", ttl_seconds=10)
        time.sleep(0.1)
        assert cache.get("ns:alive") == "here"


# ---------------------------------------------------------------------------
# wrap() — cache-through
# ---------------------------------------------------------------------------

class TestWrap:
    def test_wrap_miss_calls_fn(self, cache):
        calls = []

        def compute():
            calls.append(1)
            return {"computed": True}

        result = cache.wrap("ns:wrap1", 60, compute)
        assert result == {"computed": True}
        assert len(calls) == 1

    def test_wrap_hit_skips_fn(self, cache):
        cache.set("ns:wrap2", "cached", ttl_seconds=60)
        calls = []
        result = cache.wrap("ns:wrap2", 60, lambda: calls.append(1) or "new")
        assert result == "cached"
        assert len(calls) == 0

    def test_wrap_with_none_value(self, cache):
        """wrap() must not confuse cached None with a cache miss."""
        call_count = 0

        def returns_none():
            nonlocal call_count
            call_count += 1
            return None

        r1 = cache.wrap("ns:wnone", 60, returns_none)
        assert r1 is None
        assert call_count == 1

        r2 = cache.wrap("ns:wnone", 60, returns_none)
        assert r2 is None
        assert call_count == 1  # fn NOT called again

    def test_wrap_with_falsy_values(self, cache):
        """Falsy values (0, '', [], False) must be cached correctly."""
        for i, val in enumerate([0, "", [], False]):
            key = f"ns:falsy{i}"
            called = []
            cache.wrap(key, 60, lambda v=val: (called.append(1), v)[1])
            assert len(called) == 1
            called.clear()
            result = cache.wrap(key, 60, lambda: (called.append(1), "WRONG")[1])
            assert result == val
            assert len(called) == 0


# ---------------------------------------------------------------------------
# delete / clear / size
# ---------------------------------------------------------------------------

class TestDeleteClearSize:
    def test_delete_existing(self, cache):
        cache.set("ns:del", "val", ttl_seconds=60)
        assert cache.delete("ns:del") is True
        assert cache.get("ns:del") is None

    def test_delete_nonexistent(self, cache):
        assert cache.delete("ns:nope") is False

    def test_clear_removes_all(self, cache):
        cache.set("ns:a", 1, ttl_seconds=60)
        cache.set("ns:b", 2, ttl_seconds=60)
        removed = cache.clear()
        assert removed == 2
        assert cache.get("ns:a") is None
        assert cache.get("ns:b") is None

    def test_clear_empty_cache(self, cache):
        assert cache.clear() == 0

    def test_size_counts_live_entries(self, cache):
        cache.set("ns:s1", 1, ttl_seconds=60)
        cache.set("ns:s2", 2, ttl_seconds=60)
        assert cache.size() == 2

    def test_size_excludes_expired(self, cache):
        cache.set("ns:e", "old", ttl_seconds=1)
        cache.set("ns:l", "new", ttl_seconds=60)
        time.sleep(1.1)
        assert cache.size() == 1


# ---------------------------------------------------------------------------
# evict_expired
# ---------------------------------------------------------------------------

class TestEvictExpired:
    def test_evict_removes_expired_entries(self, cache):
        cache.set("ns:e1", "a", ttl_seconds=1)
        cache.set("ns:e2", "b", ttl_seconds=1)
        cache.set("ns:live", "c", ttl_seconds=60)
        time.sleep(1.1)
        evicted = cache.evict_expired()
        assert evicted == 2
        assert cache.get("ns:live") == "c"

    def test_evict_nothing_to_remove(self, cache):
        cache.set("ns:ok", "val", ttl_seconds=60)
        assert cache.evict_expired() == 0


# ---------------------------------------------------------------------------
# Hit / miss stats (via cache.stats.hits / cache.stats.misses)
# ---------------------------------------------------------------------------

class TestStats:
    def test_hit_on_existing_key(self, cache):
        cache.set("q2comps:x", "val", ttl_seconds=60)
        cache.get("q2comps:x")
        assert cache.stats.hits == {"q2comps": 1}
        assert cache.stats.misses == {}

    def test_miss_on_absent_key(self, cache):
        cache.get("q2comps:absent")
        assert cache.stats.misses == {"q2comps": 1}
        assert cache.stats.hits == {}

    def test_miss_on_expired_key(self, cache):
        cache.set("img2id:exp", "val", ttl_seconds=1)
        time.sleep(1.1)
        cache.get("img2id:exp")
        assert cache.stats.misses == {"img2id": 1}

    def test_multiple_namespaces(self, cache):
        cache.set("q2comps:a", 1, ttl_seconds=60)
        cache.set("img2id:b", 2, ttl_seconds=60)
        cache.get("q2comps:a")
        cache.get("img2id:b")
        cache.get("url2parsed:miss")
        assert cache.stats.hits == {"q2comps": 1, "img2id": 1}
        assert cache.stats.misses == {"url2parsed": 1}

    def test_snapshot(self, cache):
        cache.set("ns:s", 1, ttl_seconds=60)
        cache.get("ns:s")
        cache.get("ns:miss")
        snap = cache.stats.snapshot()
        assert snap == {"hits": {"ns": 1}, "misses": {"ns": 1}}

    def test_wrap_records_stats(self, cache):
        cache.wrap("ns:ws", 60, lambda: "first")
        assert cache.stats.misses == {"ns": 1}
        assert cache.stats.hits == {}
        cache.wrap("ns:ws", 60, lambda: "second")
        assert cache.stats.hits == {"ns": 1}
        assert cache.stats.misses == {"ns": 1}

    def test_default_namespace_for_bare_key(self, cache):
        cache.get("bare_key_no_colon")
        assert cache.stats.misses == {"_default": 1}

    def test_cumulative_counts(self, cache):
        cache.set("ns:c", "val", ttl_seconds=60)
        for _ in range(5):
            cache.get("ns:c")
        assert cache.stats.hits == {"ns": 5}


# ---------------------------------------------------------------------------
# In-memory database
# ---------------------------------------------------------------------------

class TestInMemory:
    def test_in_memory_basic(self, mem_cache):
        mem_cache.set("ns:m", [1, 2], ttl_seconds=60)
        assert mem_cache.get("ns:m") == [1, 2]

    def test_in_memory_ttl(self, mem_cache):
        mem_cache.set("ns:t", "val", ttl_seconds=1)
        time.sleep(1.1)
        assert mem_cache.get("ns:t") is None


# ---------------------------------------------------------------------------
# Context manager
# ---------------------------------------------------------------------------

class TestContextManager:
    def test_context_manager(self, tmp_path):
        with SQLiteCache(str(tmp_path / "ctx.db")) as c:
            c.set("ns:ctx", "works", ttl_seconds=60)
            assert c.get("ns:ctx") == "works"


# ---------------------------------------------------------------------------
# Key helpers
# ---------------------------------------------------------------------------

class TestKeyHelpers:
    def test_key_image_to_id(self):
        k = key_image_to_id("abc123")
        assert k == "img2id:v1:abc123"

    def test_key_image_to_id_custom_version(self):
        k = key_image_to_id("abc", version="v2")
        assert k == "img2id:v2:abc"

    def test_key_query_to_comps(self):
        k = key_query_to_comps("ebay", "vintage lamp")
        assert k.startswith("q2comps:ebay:v1:")
        assert len(k.split(":")[-1]) == 32  # SHA-256 truncated

    def test_key_query_to_comps_deterministic(self):
        a = key_query_to_comps("ebay", "same query")
        b = key_query_to_comps("ebay", "same query")
        assert a == b

    def test_key_query_to_comps_different_queries(self):
        a = key_query_to_comps("ebay", "query A")
        b = key_query_to_comps("ebay", "query B")
        assert a != b

    def test_key_query_to_comps_different_sources(self):
        a = key_query_to_comps("ebay", "lamp")
        b = key_query_to_comps("mercari", "lamp")
        assert a != b

    def test_key_url_to_parsed(self):
        k = key_url_to_parsed("poshmark", "https://poshmark.com/listing/abc")
        assert k.startswith("url2parsed:poshmark:v1:")

    def test_namespace_of_standard_key(self):
        assert namespace_of("q2comps:ebay:v1:hash") == "q2comps"

    def test_namespace_of_bare_key(self):
        assert namespace_of("nocolon") == "_default"


# ---------------------------------------------------------------------------
# Protocol conformance
# ---------------------------------------------------------------------------

class TestProtocol:
    def test_sqlite_cache_satisfies_protocol(self, cache):
        """Verify SQLiteCache exposes all methods from the Cache protocol."""
        assert callable(cache.get)
        assert callable(cache.set)
        assert callable(cache.wrap)
        assert callable(cache.delete)
        assert callable(cache.clear)
        assert hasattr(cache, "stats")
        assert hasattr(cache.stats, "hits")
        assert hasattr(cache.stats, "misses")
        assert hasattr(cache.stats, "snapshot")
