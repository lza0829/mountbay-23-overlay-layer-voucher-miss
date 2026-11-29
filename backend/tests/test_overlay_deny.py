
"""05 只读叠写 · 硬拒分支夹具（deny）。

只读挂上发起写：写稳定失败，不得出现 ovl- 叠写层号；写尝试必须留痕；
写尝试与改只读并发必须失败闭。硬拒与复制两套夹具分文件。
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from app.modules import tip_05_ro_overlay_write as 叠写
from conftest import (
    库文件,
    建挂载,
    建名空间,
    夹具目录,
    物化号,
    读夹具,
)

禁止字段 = ("升格截止", "升格窗截止", "升格审计", "升格审计行", "升格窗审计")


def 断言无升格字段(载荷) -> None:
    if isinstance(载荷, dict):
        for k, v in 载荷.items():
            assert not any(b in str(k) for b in 禁止字段), f"字段表出现升格字段: {k}"
            断言无升格字段(v)
    elif isinstance(载荷, list):
        for v in 载荷:
            断言无升格字段(v)


def 直接库():
    c = sqlite3.connect(库文件)
    c.row_factory = sqlite3.Row
    return c


def test_夹具文件与锁名():
    deny = 读夹具("deny")
    assert deny["fixture"] == "05-ro-overlay-write"
    assert deny["lock"] == "ro-overlay-try"
    assert deny["policy"] == "deny"
    assert deny["write_try_id"].startswith("wt-")
    cow = 读夹具("cow")
    assert cow["policy"] == "cow"
    assert cow["layer_id"].startswith("ovl-")
    assert (夹具目录 / "ro-overlay-try").parent == 夹具目录


def test_硬拒写稳定失败且无层号(client, monkeypatch):
    fx = 读夹具("deny")
    物化号(monkeypatch, 叠写, 尝试号=fx["write_try_id"])

    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="deny")

    
    for i in range(3):
        r = client.post(f"/mnt/{m['挂载号']}/write-try", json={"内容": f"x{i}"})
        assert r.status_code == fx["expect"]["write_status"], r.text
        body = r.json()
        assert body["try_ok"] is False
        assert body["结果"] == "拒绝"
        assert body["write_try_id"].startswith("wt-")
        
        assert "layer_id" not in body
        assert "层号" not in body

    
    ledger = client.get("/写尝试账").json()
    assert len(ledger) == 3
    for row in ledger:
        assert row["write_try_id"].startswith("wt-")
        assert row["readonly"] is True
        assert row["结果"] == "拒绝"
        assert row["layer_id"] == ""
        assert row["层号"] == ""

    layers = client.get("/叠写层账").json()
    assert layers == []

    audit = client.get("/载界验").json()
    assert audit["valid"] is True, audit
    assert audit["叠写层数"] == 0
    assert audit["叠写层号"] == []
    assert audit["写尝试数"] == 3
    断言无升格字段(audit)


def test_探针字段可区分硬拒(client, monkeypatch):
    fx = 读夹具("deny")
    物化号(monkeypatch, 叠写, 尝试号=fx["write_try_id"])
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="deny")

    probe0 = client.get(f"/mnt/{m['挂载号']}/overlay").json()
    assert set(fx["probe_fields"]).issubset(probe0)
    assert probe0["readonly"] is True
    assert probe0["try_ok"] is False  
    assert probe0["layer_id"] == ""
    assert probe0["valid"] is True

    r = client.post(f"/mnt/{m['挂载号']}/write-try", json={"内容": "deny"})
    assert r.status_code == 403

    probe = client.get(f"/mnt/{m['挂载号']}/overlay").json()
    assert probe["readonly"] is True
    assert probe["try_ok"] is False
    assert probe["layer_id"] == ""
    assert probe["valid"] is True
    assert probe["write_try_id"] == fx["write_try_id"]
    断言无升格字段(probe)

    
    rd = client.get(f"/mnt/{m['挂载号']}/read").json()
    assert rd["来源"] == "底层"
    assert rd["layer_id"] == ""


def test_挂载账层号列为空串(client):
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="deny")
    rows = client.get("/挂载账").json()
    row = next(x for x in rows if x["挂载号"] == m["挂载号"])
    assert row["readonly"] is True
    assert row["叠写策略"] == "deny"
    
    assert row["layer_id"] == ""
    assert row["层号"] == ""


def test_无尝试账的静默成功非法(client):
    """所有成功写尝试都必须有 wt- 尝试账；反之拒绝尝试不得带层号。"""

    ns = 建名空间(client)
    deny_m = 建挂载(client, ns, 只读=True, 策略="deny", 目标="/mnt/deny")
    client.post(f"/mnt/{deny_m['挂载号']}/write-try", json={"内容": "a"})

    with 直接库() as c:
        attempts = c.execute("SELECT * FROM 写尝试账").fetchall()
        assert len(attempts) == 1
        assert attempts[0]["结果"] == "拒绝"
        assert attempts[0]["层号"] == ""
        assert c.execute("SELECT COUNT(*) n FROM 叠写层账").fetchone()["n"] == 0

    audit = client.get("/载界验").json()
    assert audit["valid"] is True


def test_并发写与改只读失败闭(client):
    """写尝试与改只读交错：后到者 409，绝不半成功。"""

    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="deny")
    mid = m["挂载号"]

    with 叠写.叠写闸(mid):
        
        w = client.post(f"/mnt/{mid}/write-try", json={"内容": "racy"})
        assert w.status_code == 409, w.text
        assert w.json()["try_ok"] is False
        assert "layer_id" not in w.json()

        
        t = client.post(f"/mnt/{mid}/readonly", json={"只读": False})
        assert t.status_code == 409, t.text
        assert t.json()["valid"] is False

    
    row = next(x for x in client.get("/挂载账").json() if x["挂载号"] == mid)
    assert row["readonly"] is True
    assert row["只读版本"] == 0
    assert row["layer_id"] == ""

    
    ledger = client.get("/写尝试账", params={"挂载号": mid}).json()
    assert len(ledger) == 1
    assert ledger[0]["结果"] == "拒绝"
    assert ledger[0]["layer_id"] == ""

    
    ok = client.post(f"/mnt/{mid}/readonly", json={"只读": False})
    assert ok.status_code == 200, ok.text
    assert ok.json()["readonly"] is False


def test_改只读交错后写尝试仍可核(client):
    """先改只读、后写：写尝试按最新只读标志裁决，不出现半成功账。"""

    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="deny")
    mid = m["挂载号"]

    assert client.post(f"/mnt/{mid}/readonly", json={"只读": False}).status_code == 200
    w = client.post(f"/mnt/{mid}/write-try", json={"内容": "w"})
    assert w.status_code == 200, w.text
    assert w.json()["readonly"] is False
    
    assert w.json()["layer_id"] == ""
    ledger = client.get("/写尝试账", params={"挂载号": mid}).json()
    assert len(ledger) == 1
    assert ledger[0]["try_ok"] is True
    assert ledger[0]["readonly"] is False
    assert ledger[0]["层号"] == ""

    v = client.get("/载界验").json()
    assert v["valid"] is True, v


def test_载界验能抓出硬拒却带层的坏账(client):
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="deny")
    mid = m["挂载号"]
    assert client.get("/载界验").json()["valid"] is True

    
    with 直接库() as c:
        c.execute(
            """
            INSERT INTO 叠写层账(层号, 挂载号, 内容, 状态, 建时, 删时, write_try_id)
            VALUES ('ovl-bad-0001', ?, '坏账', '在用', '2026-01-01T00:00:00Z', '', '')
            """,
            (mid,),
        )
        c.commit()

    v = client.get("/载界验").json()
    assert v["valid"] is False
    assert any("硬拒" in x for x in v["issues"]), v


def test_前端层号列渲染空串且不藏写钮():
    """硬拒夹具层号列必须是空串文本格；写按钮不得靠前端隐藏。"""

    js = (夹具目录.parent.parent / "frontend" / "src" / "pages" / "挂载账.jsx").read_text(
        encoding="utf-8"
    )
    
    assert '{r.layer_id || ""}' in js
    assert "r.layer_id &&" not in js
    assert 'hidden' not in js
    assert "display: none" not in js

    台 = (夹具目录.parent.parent / "frontend" / "src" / "pages" / "叠写台.jsx").read_text(
        encoding="utf-8"
    )
    
    assert "发起写" in 台
    assert "!r.readonly" not in 台
    assert "r.readonly &&" not in 台
    
    assert "只读徽标" in 台 and "层号" in 台
    
    for 禁 in 禁止字段:
        assert 禁 not in 台
        assert 禁 not in js
