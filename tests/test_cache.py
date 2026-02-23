import time
from src.cache.sqlite_cache import SQLiteCache


def test_sqlite_cache_ttl(tmp_path):
    db = tmp_path / 'cache.sqlite3'
    c = SQLiteCache(str(db))
    c.set('k', {'a': 1}, ttl_seconds=1)
    assert c.get('k') == {'a': 1}
    time.sleep(1.1)
    assert c.get('k') is None
