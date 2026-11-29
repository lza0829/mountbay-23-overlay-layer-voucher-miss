
"""05 刀口测试夹具：临时库、夹具文件读取、夹具锁、号段物化。

所有夹具与用例共享 ``fixtures/05-ro-overlay-write/ro-overlay-try`` 这把锁，
避免并行跑用例时互相踩账。
"""

from __future__ import annotations

import fcntl
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

根 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(根))


_临时目录 = Path(tempfile.mkdtemp(prefix="mountbay-05-"))
os.environ["数据目录"] = str(_临时目录)
os.environ.setdefault("预置目录", str(根.parent / "fixtures"))

库文件 = _临时目录 / "载界.db"

夹具目录 = 根.parent / "fixtures" / "05-ro-overlay-write"
锁文件 = 夹具目录 / "ro-overlay-try"

夹具目录23 = 根.parent / "fixtures" / "23-overlay-layer-voucher"
锁文件23 = 夹具目录23 / "layer-voucher"


from fastapi.testclient import TestClient  

from app.main import app  


@pytest.fixture(scope="session", autouse=True)
def 夹具锁():
    """独占 05 夹具锁；并行跑同一组夹具时失败闭而不是交错。

    夹具目录在本机可写时锁文件就是 ``fixtures/05-ro-overlay-write/ro-overlay-try``；
    若夹具以只读方式挂载（如容器内 ``:ro``），回退到临时目录下的同名锁，
    仍然保证同一组夹具串行。
    """

    夹具目录.mkdir(parents=True, exist_ok=True)
    try:
        句柄 = open(锁文件, "a+", encoding="utf-8")
    except OSError:
        句柄 = open(Path(tempfile.gettempdir()) / "ro-overlay-try", "a+", encoding="utf-8")
    with 句柄:
        fcntl.flock(句柄.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(句柄.fileno(), fcntl.LOCK_UN)


@pytest.fixture()
def 全新库():
    库文件.unlink(missing_ok=True)
    yield 库文件
    库文件.unlink(missing_ok=True)


@pytest.fixture(scope="session", autouse=True)
def 夹具锁23():
    """独占 23 夹具锁（层凭证同票叠 / 开层缺口叠）；并行跑时失败闭。"""

    夹具目录23.mkdir(parents=True, exist_ok=True)
    try:
        句柄 = open(锁文件23, "a+", encoding="utf-8")
    except OSError:
        句柄 = open(Path(tempfile.gettempdir()) / "layer-voucher", "a+", encoding="utf-8")
    with 句柄:
        fcntl.flock(句柄.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(句柄.fileno(), fcntl.LOCK_UN)


@pytest.fixture()
def client(全新库):
    with TestClient(app) as c:
        yield c


def 读夹具(名: str) -> dict:
    """读 05 夹具文件；名不含扩展名（deny / cow / page）。"""

    p = 夹具目录 / f"{名}.json"
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def 读夹具23(名: str) -> dict:
    """读 23 夹具文件（层凭证同票叠 / 开层缺口叠）。"""

    p = 夹具目录23 / f"{名}.json"
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def 建名空间(client, 别名: str = "夹具名空间") -> str:
    r = client.post("/演示/入册", json={"别名": 别名})
    assert r.status_code == 200, r.text
    return r.json()["名空间键"]


def 建挂载(client, 名空间键: str, *, 只读: bool, 策略: str, 目标: str = "/mnt/fx") -> dict:
    r = client.post(
        "/演示/申请挂载",
        json={
            "名空间键": 名空间键,
            "源路径": "/demo/src",
            "目标路径": 目标,
            "传播": "private",
            "只读": 只读,
            "叠写策略": 策略,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def 物化号(monkeypatch, 模块, *, 尝试号: str, 层号: str | None = None):
    """把夹具里的 write_try_id / 层号物化到运行期：第一次调用返回夹具号。

    后续调用回落到随机号，避免同一用例里重复主键。
    """

    首 = {"尝试": 尝试号, "层": 层号}

    def 下尝试号() -> str:
        if 首["尝试"]:
            v = 首["尝试"]
            首["尝试"] = ""
            return v
        return "wt-" + uuid.uuid4().hex[:12]

    def 下层号() -> str:
        if 首["层"]:
            v = 首["层"]
            首["层"] = ""
            return v
        return "ovl-" + uuid.uuid4().hex[:12]

    monkeypatch.setattr(模块, "新尝试号", 下尝试号)
    if 层号 is not None:
        monkeypatch.setattr(模块, "新层号", 下层号)


def 物化凭证号(monkeypatch, 模块, *, 凭证号: str):
    """把夹具里的凭证号物化到运行期：第一次调用返回夹具号，之后回落随机号。"""

    首 = {"凭证": 凭证号}

    def 下凭证号() -> str:
        if 首["凭证"]:
            v = 首["凭证"]
            首["凭证"] = ""
            return v
        return "ovv-" + uuid.uuid4().hex[:12]

    monkeypatch.setattr(模块, "新凭证号", 下凭证号)
