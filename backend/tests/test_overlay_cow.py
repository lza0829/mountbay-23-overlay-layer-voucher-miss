
"""05 只读叠写 · 写时复制分支夹具（cow）。

只读挂上发起写：写成功并产生可查的 ``ovl-`` 层号；读走上层；
卸载时层号与挂载同票删。硬拒与复制两套夹具分文件。
"""

from __future__ import annotations

import sqlite3

from app.modules import tip_05_ro_overlay_write as 叠写
from conftest import (
    库文件,
    建挂载,
    建名空间,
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


def test_复制写成功并产生可查层号(client, monkeypatch):
    fx = 读夹具("cow")
    物化号(monkeypatch, 叠写, 尝试号=fx["write_try_id"], 层号=fx["layer_id"])

    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow")
    mid = m["挂载号"]

    r = client.post(f"/mnt/{mid}/write-try", json={"内容": "上层内容"})
    assert r.status_code == fx["expect"]["write_status"], r.text
    body = r.json()
    assert body["try_ok"] is True
    assert body["结果"] == "成功"
    assert body["write_try_id"] == fx["write_try_id"]
    assert body["layer_id"] == fx["layer_id"]
    assert body["layer_id"].startswith("ovl-")

    
    layers = client.get("/叠写层账").json()
    assert len(layers) == 1
    assert layers[0]["层号"] == fx["layer_id"]
    assert layers[0]["状态"] == "在用"
    assert layers[0]["write_try_id"] == fx["write_try_id"]

    row = next(x for x in client.get("/挂载账").json() if x["挂载号"] == mid)
    assert row["readonly"] is True
    assert row["layer_id"] == fx["layer_id"]

    
    rd = client.get(f"/mnt/{mid}/read").json()
    assert rd["来源"] == "叠写层"
    assert rd["内容"] == "上层内容"
    assert rd["layer_id"] == fx["layer_id"]

    audit = client.get("/载界验").json()
    assert audit["valid"] is True, audit
    assert audit["叠写层数"] == 1
    assert audit["叠写层号"] == [fx["layer_id"]]
    断言无升格字段(audit)


def test_探针可区分复制(client, monkeypatch):
    fx = 读夹具("cow")
    物化号(monkeypatch, 叠写, 尝试号=fx["write_try_id"], 层号=fx["layer_id"])
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow")
    mid = m["挂载号"]

    client.post(f"/mnt/{mid}/write-try", json={"内容": "cow"})
    probe = client.get(f"/mnt/{mid}/overlay").json()
    assert probe["readonly"] is True
    assert probe["try_ok"] is True
    assert probe["layer_id"] == fx["layer_id"]
    assert probe["valid"] is True
    assert probe["write_try_id"] == fx["write_try_id"]
    断言无升格字段(probe)

    
    deny = 读夹具("deny")
    物化号(monkeypatch, 叠写, 尝试号=deny["write_try_id"])
    d = 建挂载(client, ns, 只读=True, 策略="deny", 目标="/mnt/deny")
    client.post(f"/mnt/{d['挂载号']}/write-try", json={"内容": "deny"})
    dprobe = client.get(f"/mnt/{d['挂载号']}/overlay").json()
    assert (dprobe["try_ok"], dprobe["layer_id"]) != (probe["try_ok"], probe["layer_id"])
    assert dprobe["readonly"] == probe["readonly"] is True
    assert dprobe["valid"] and probe["valid"]


def test_两次复制写共享同一层号_账仍同票(client, monkeypatch):
    fx = 读夹具("cow")
    物化号(monkeypatch, 叠写, 尝试号=fx["write_try_id"], 层号=fx["layer_id"])
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow")
    mid = m["挂载号"]

    client.post(f"/mnt/{mid}/write-try", json={"内容": "第一版"})
    r2 = client.post(f"/mnt/{mid}/write-try", json={"内容": "第二版"})
    assert r2.status_code == 200
    
    assert r2.json()["layer_id"] == fx["layer_id"]

    layers = client.get("/叠写层账").json()
    assert len(layers) == 1
    assert layers[0]["内容"] == "第二版"
    assert layers[0]["write_try_id"] == r2.json()["write_try_id"]

    ledger = client.get("/写尝试账", params={"挂载号": mid}).json()
    assert len(ledger) == 2
    assert all(x["层号"] == fx["layer_id"] for x in ledger)
    assert all(x["write_try_id"].startswith("wt-") for x in ledger)
    assert client.get("/载界验").json()["valid"] is True


def test_卸载层号与挂载同票删(client, monkeypatch):
    fx = 读夹具("cow")
    物化号(monkeypatch, 叠写, 尝试号=fx["write_try_id"], 层号=fx["layer_id"])
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow")
    mid = m["挂载号"]

    client.post(f"/mnt/{mid}/write-try", json={"内容": "待卸"})
    assert client.get("/载界验").json()["叠写层数"] == 1

    u = client.post(f"/mnt/{mid}/umount")
    assert u.status_code == 200, u.text
    body = u.json()
    assert body["状态"] == "已卸"
    assert body["删除层号"] == [fx["layer_id"]]
    
    assert body["层号"] == ""
    assert body["layer_id"] == ""

    layers = client.get("/叠写层账").json()
    assert len(layers) == 1
    assert layers[0]["状态"] == "已删"
    assert layers[0]["删时"] != ""

    audit = client.get("/载界验").json()
    assert audit["valid"] is True, audit
    assert audit["叠写层数"] == 0
    assert audit["叠写层号"] == []

    
    probe = client.get(f"/mnt/{mid}/overlay").json()
    assert probe["layer_id"] == ""
    assert probe["valid"] is True


def test_卸载后层账仍在但不再可读数_且无静默成功(client, monkeypatch):
    fx = 读夹具("cow")
    物化号(monkeypatch, 叠写, 尝试号=fx["write_try_id"], 层号=fx["layer_id"])
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow")
    mid = m["挂载号"]
    client.post(f"/mnt/{mid}/write-try", json={"内容": "x"})
    client.post(f"/mnt/{mid}/umount")

    
    w = client.post(f"/mnt/{mid}/write-try", json={"内容": "after"})
    assert w.status_code == 409
    assert w.json()["try_ok"] is False
    ledger = client.get("/写尝试账", params={"挂载号": mid}).json()
    assert len(ledger) == 2
    assert ledger[0]["结果"] == "拒绝"
    assert ledger[0]["层号"] == ""
    assert client.get("/载界验").json()["valid"] is True


def test_复制挂载并发写与改只读失败闭(client, monkeypatch):
    fx = 读夹具("cow")
    物化号(monkeypatch, 叠写, 尝试号=fx["write_try_id"], 层号=fx["layer_id"])
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow")
    mid = m["挂载号"]
    client.post(f"/mnt/{mid}/write-try", json={"内容": "先写"})

    with 叠写.叠写闸(mid):
        w = client.post(f"/mnt/{mid}/write-try", json={"内容": "并发写"})
        assert w.status_code == 409
        assert w.json()["try_ok"] is False
        t = client.post(f"/mnt/{mid}/readonly", json={"只读": False})
        assert t.status_code == 409

    
    t2 = client.post(f"/mnt/{mid}/readonly", json={"只读": False})
    assert t2.status_code == 409, t2.text
    assert "叠写层" in t2.json()["detail"]

    row = next(x for x in client.get("/挂载账").json() if x["挂载号"] == mid)
    assert row["readonly"] is True
    assert row["layer_id"] == fx["layer_id"]
    assert client.get("/载界验").json()["valid"] is True


def test_载界验抓出复制层脱票(client):
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow")
    mid = m["挂载号"]
    client.post(f"/mnt/{mid}/write-try", json={"内容": "ok"})
    assert client.get("/载界验").json()["valid"] is True

    
    with 直接库() as c:
        c.execute("UPDATE 写尝试账 SET 层号='ovl-ghost' WHERE 挂载号=?", (mid,))
        c.commit()

    v = client.get("/载界验").json()
    assert v["valid"] is False
    assert any("不可查" in x for x in v["issues"]), v


def test_复制夹具字段表不含升格字段():
    fx = 读夹具("cow")
    for 禁 in 禁止字段:
        assert 禁 not in str(fx)
    assert set(fx["probe_fields"]) == {"readonly", "try_ok", "layer_id", "valid"}
    assert fx["account_table"]["layer_cell"].startswith("ovl-")
