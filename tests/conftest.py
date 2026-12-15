"""pytest 共享夹具：在任何测试模块导入前固化进程级 Settings。

所有测试共享同一个会话级 SQLite 数据库；无论模块收集顺序如何，
数据库与 mock 配置都完全确定，消除「导入顺序决定 DATABASE_URL」的问题。
单文件运行时同样生效（pytest 总是先加载 conftest）。
"""
import atexit
import os
import uuid
from pathlib import Path

_TEST_DB_PATH = Path(f"./data/test_session_{uuid.uuid4().hex}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_PATH.as_posix()}"
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["AI_MODE"] = "mock"
os.environ["SEARCH_MODE"] = "mock"
os.environ["HOTLIST_MODE"] = "mock"

from app.config import get_settings  # noqa: E402  （必须在 env 设置之后导入）

get_settings()  # 提前固化 lru_cache 的进程级 Settings


def _cleanup_test_db():
    try:
        from app.database import engine
        engine.dispose()
    except Exception:
        pass
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(_TEST_DB_PATH) + suffix)
        try:
            if p.exists():
                p.unlink()
        except OSError:
            pass


atexit.register(_cleanup_test_db)
