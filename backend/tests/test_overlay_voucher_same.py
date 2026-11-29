"""23 叠写层凭证 · 层凭证同票叠（正例）。

拍板同票层凭证臂：首次叠写成功同票落下挂载号、层号、路径摘要、凭证时刻；
此后同路径再写必须先消化凭证；再写与凭证同笔，层号集合不得变大。
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from app.modules import tip_05_ro_overlay_write as 叠写
from app.modules import 叠写层凭证 as 层凭证
from conftest import (
    库文件,
    建挂载,
    建名空间,
    夹具目录23,
    物化凭证号,
    物化号,
    读夹具23,
)


def 直接库():
    c = sqlite3.connect(库文件)
    c.row_factory = sqlite3.Row
    return c


def 物化(fx, monkeypatch):
    物化号(monkeypatch, 叠写, 尝试号=fx["write_try_id"], 层号=fx["layer_id"])
    物化凭证号(monkeypatch, 层凭证, 凭证号=fx["voucher_id"])


def 核证行(client, mid):
    v = client.get("/核证/叠写凭证").json()
    return next((r for r in v["rows"] if r["挂载号"] == mid), None), v


def test_夹具23文件与锁名():
    fx = 读夹具23("层凭证同票叠")
    assert fx["fixture"] == "23-overlay-layer-voucher"
    assert fx["lock"] == "layer-voucher"
    assert fx["arm"] == "同票层凭证臂"
    assert fx["错码"] == "叠写凭证空"
    assert fx["layer_id"].startswith("ovl-")
    assert fx["voucher_id"].startswith("ovv-")
    gap = 读夹具23("开层缺口叠")
    assert gap["arm"] == "同票层凭证臂"
    assert (夹具目录23 / "layer-voucher").parent == 夹具目录23


def test_首次叠写成功同票落层凭证(client, monkeypatch):
    fx = 读夹具23("层凭证同票叠")
    物化(fx, monkeypatch)
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow", 目标=fx["target"])
    mid = m["挂载号"]

    r = client.post(f"/mnt/{mid}/write-try", json={"内容": "首写"})
    assert r.status_code == fx["expect"]["first_status"], r.text
    assert r.json()["layer_id"] == fx["layer_id"]

    with 直接库() as c:
        rows = c.execute("SELECT * FROM 叠写层凭证表").fetchall()
        assert len(rows) == 1
        v = rows[0]
        assert v["挂载号"] == mid
        assert v["层号"] == fx["layer_id"]
        assert v["凭证号"] == fx["voucher_id"]
        assert v["状态"] == "在用"
        assert v["路径摘要"] == 层凭证.路径折叠(fx["target"])
        assert v["时刻"] != ""  # 凭证时刻同票落下

    row, 现场 = 核证行(client, mid)
    assert row["层号"] == fx["layer_id"]
    assert row["路径摘要"] == 层凭证.路径折叠(fx["target"])
    assert row["凭证有无"] is True
    assert row["唯一层灯"] == fx["expect"]["unique_light"] == "绿"
    assert row["核对位"] is True
    assert 现场["层集合"] == [fx["layer_id"]]
    assert 现场["valid"] is True

    audit = client.get("/载界验").json()
    assert audit["valid"] is True, audit
    assert audit["叠写凭证数"] == 1

    probe = client.get(f"/mnt/{mid}/overlay").json()
    assert probe["valid"] is True
    assert probe["凭证有无"] is True
    assert probe["唯一层灯"] == "绿"
    assert probe["路径摘要"] == 层凭证.路径折叠(fx["target"])


def test_再写同路径层号集合不变(client, monkeypatch):
    fx = 读夹具23("层凭证同票叠")
    物化(fx, monkeypatch)
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow", 目标=fx["target"])
    mid = m["挂载号"]

    client.post(f"/mnt/{mid}/write-try", json={"内容": "第一版"})
    r2 = client.post(f"/mnt/{mid}/write-try", json={"内容": "第二版"})
    assert r2.status_code == fx["expect"]["second_status"], r2.text

    # 断言盯第二次层号集合：不得变大，仍是首写那一层
    assert r2.json()["layer_id"] == fx["layer_id"]
    layers = client.get("/叠写层账").json()
    assert {x["层号"] for x in layers} == set(fx["expect"]["layer_set"])
    assert len(layers) == 1

    # 再写先消化凭证：同一凭证同票记下第二笔写尝试
    with 直接库() as c:
        rows = c.execute("SELECT * FROM 叠写层凭证表").fetchall()
        assert len(rows) == 1
        assert rows[0]["凭证号"] == fx["voucher_id"]
        assert rows[0]["状态"] == "在用"
        载荷 = json.loads(rows[0]["载荷"])
        assert 载荷["消化数"] == 1
        assert 载荷["近消化尝试"] == r2.json()["write_try_id"]
        assert 载荷["首写尝试"] == fx["write_try_id"]

    ledger = client.get("/写尝试账", params={"挂载号": mid}).json()
    assert len(ledger) == 2
    assert all(x["层号"] == fx["layer_id"] for x in ledger)

    row, 现场 = 核证行(client, mid)
    assert row["唯一层灯"] == "绿"
    assert row["核对位"] is True
    assert 现场["层集合"] == fx["expect"]["layer_set"]
    assert client.get("/载界验").json()["valid"] is True


def test_路径摘要为首次写折叠值且跨再写稳定(client, monkeypatch):
    fx = 读夹具23("层凭证同票叠")
    物化(fx, monkeypatch)
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow", 目标=fx["target"])
    mid = m["挂载号"]

    client.post(f"/mnt/{mid}/write-try", json={"内容": "一"})
    with 直接库() as c:
        首摘要 = c.execute("SELECT 路径摘要 FROM 叠写层凭证表").fetchone()["路径摘要"]
    assert 首摘要 == 层凭证.路径折叠(fx["target"])

    client.post(f"/mnt/{mid}/write-try", json={"内容": "二"})
    client.post(f"/mnt/{mid}/write-try", json={"内容": "三"})
    with 直接库() as c:
        rows = c.execute("SELECT 路径摘要 FROM 叠写层凭证表").fetchall()
        assert len(rows) == 1
        assert rows[0]["路径摘要"] == 首摘要  # 路径摘要=首次写折叠值

    row, _ = 核证行(client, mid)
    assert row["路径摘要"] == 首摘要


def test_卸载清层带走凭证层号(client, monkeypatch):
    fx = 读夹具23("层凭证同票叠")
    物化(fx, monkeypatch)
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow", 目标=fx["target"])
    mid = m["挂载号"]
    client.post(f"/mnt/{mid}/write-try", json={"内容": "待卸"})

    u = client.post(f"/mnt/{mid}/umount")
    assert u.status_code == 200, u.text
    body = u.json()
    assert body["删除层号"] == [fx["layer_id"]]
    # 清层清单带凭证层号（本题指纹）
    assert body["凭证层号"] == [fx["layer_id"]]
    assert body["撤回凭证"] == [fx["voucher_id"]]

    with 直接库() as c:
        v = c.execute("SELECT * FROM 叠写层凭证表").fetchone()
        assert v["状态"] == "已撤"
        assert v["层号"] == fx["layer_id"]

    row, 现场 = 核证行(client, mid)
    assert row["凭证有无"] is False
    assert row["凭证态"] == "已撤"
    assert row["唯一层灯"] == "灭"
    assert 现场["层集合"] == []

    audit = client.get("/载界验").json()
    assert audit["valid"] is True, audit
    assert audit["叠写层数"] == 0
    assert audit["叠写凭证数"] == 0


def test_半截凭证同笔撤回(client, monkeypatch):
    """凭证已写层未提交即掐断：整笔回滚；窗口结束第一层仍唯一。"""

    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow", 目标="/mnt/half")
    mid = m["挂载号"]

    def 掐断(*a, **k):
        raise RuntimeError("模拟凭证已写层未提交掐断")

    monkeypatch.setattr(层凭证, "落凭证", 掐断)
    with pytest.raises(RuntimeError):
        client.post(f"/mnt/{mid}/write-try", json={"内容": "半截"})

    # 层号与凭证同笔撤回：不留半截
    with 直接库() as c:
        assert c.execute("SELECT COUNT(*) n FROM 叠写层账").fetchone()["n"] == 0
        assert c.execute("SELECT COUNT(*) n FROM 叠写层凭证表").fetchone()["n"] == 0
        assert c.execute("SELECT COUNT(*) n FROM 写尝试账").fetchone()["n"] == 0

    monkeypatch.undo()
    r = client.post(f"/mnt/{mid}/write-try", json={"内容": "转正"})
    assert r.status_code == 200, r.text
    lid = r.json()["layer_id"]
    layers = client.get("/叠写层账").json()
    assert [x["层号"] for x in layers] == [lid]  # 窗口结束第一层仍唯一
    probe = client.get(f"/mnt/{mid}/overlay").json()
    assert probe["唯一层灯"] == "绿"
    assert client.get("/载界验").json()["valid"] is True


def test_正文与凭证补登抢锁失败闭(client, monkeypatch):
    """正文与凭证补登抢同一闸：抢不到即失败闭，禁两边绿。"""

    fx = 读夹具23("层凭证同票叠")
    物化(fx, monkeypatch)
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow", 目标=fx["target"])
    mid = m["挂载号"]
    client.post(f"/mnt/{mid}/write-try", json={"内容": "首写"})

    # 抠掉凭证，制造补登目标
    with 直接库() as c:
        c.execute("DELETE FROM 叠写层凭证表 WHERE 挂载号=?", (mid,))
        c.commit()

    with 叠写.叠写闸(mid):
        w = client.post(f"/mnt/{mid}/write-try", json={"内容": "并发写"})
        assert w.status_code == 409
        assert w.json()["try_ok"] is False
        巡 = client.post("/核证/叠写凭证/巡检", json={})
        assert 巡.status_code == 200
        补登 = [x for x in 巡.json()["补登"] if x["挂载号"] == mid]
        assert 补登 and 补登[0]["态"] == "失败闭"

    # 窗口内两边都没绿：层集合仍是首写一层，凭证仍空
    with 直接库() as c:
        assert c.execute(
            "SELECT COUNT(*) n FROM 叠写层账 WHERE 状态='在用'"
        ).fetchone()["n"] == 1
        assert c.execute(
            "SELECT COUNT(*) n FROM 叠写层凭证表 WHERE 状态='在用'"
        ).fetchone()["n"] == 0

    # 闸放开后补登成功，再写仍吃首写那层
    巡2 = client.post("/核证/叠写凭证/巡检", json={})
    补登2 = [x for x in 巡2.json()["补登"] if x["挂载号"] == mid]
    assert 补登2 and 补登2[0]["态"] == "已补登"
    r = client.post(f"/mnt/{mid}/write-try", json={"内容": "补票后再写"})
    assert r.status_code == 200
    assert r.json()["layer_id"] == fx["layer_id"]
    row, _ = 核证行(client, mid)
    assert row["唯一层灯"] == "绿"
    assert client.get("/载界验").json()["valid"] is True


def test_双写抢窗禁两层同绿(client, monkeypatch):
    fx = 读夹具23("层凭证同票叠")
    物化(fx, monkeypatch)
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow", 目标=fx["target"])
    mid = m["挂载号"]

    with 叠写.叠写闸(mid):
        for i in range(2):
            w = client.post(f"/mnt/{mid}/write-try", json={"内容": f"抢窗{i}"})
            assert w.status_code == 409
            assert w.json()["try_ok"] is False

    r = client.post(f"/mnt/{mid}/write-try", json={"内容": "落笔"})
    assert r.status_code == 200
    layers = client.get("/叠写层账").json()
    assert [x["层号"] for x in layers] == [fx["layer_id"]]  # 只此一层
    row, 现场 = 核证行(client, mid)
    assert row["唯一层灯"] == "绿"
    assert 现场["层集合"] == [fx["layer_id"]]
    ledger = client.get("/写尝试账", params={"挂载号": mid}).json()
    assert sum(1 for x in ledger if x["结果"] == "拒绝") == 2
    assert all(not (x["结果"] == "拒绝" and x["层号"]) for x in ledger)


def test_邻挂凭证禁开层(client, monkeypatch):
    fx = 读夹具23("层凭证同票叠")
    物化(fx, monkeypatch)
    ns = 建名空间(client)
    a = 建挂载(client, ns, 只读=True, 策略="cow", 目标="/mnt/na")
    b = 建挂载(client, ns, 只读=True, 策略="cow", 目标="/mnt/nb")

    ra = client.post(f"/mnt/{a['挂载号']}/write-try", json={"内容": "A"})
    la = ra.json()["layer_id"]

    # B 首写自开一层：A 的凭证按挂载号+路径摘要收口，轮不到 B 用
    rb = client.post(f"/mnt/{b['挂载号']}/write-try", json={"内容": "B"})
    assert rb.status_code == 200
    lb = rb.json()["layer_id"]
    assert lb != la
    with 直接库() as c:
        vb = c.execute(
            "SELECT * FROM 叠写层凭证表 WHERE 挂载号=? AND 状态='在用'",
            (b["挂载号"],),
        ).fetchone()
        assert vb["层号"] == lb
        assert vb["路径摘要"] == 层凭证.路径折叠("/mnt/nb")

    # 栽一张邻挂凭证（B 的凭证钉 A 的层）：载界验必须抓出来
    with 直接库() as c:
        c.execute(
            "INSERT INTO 叠写层凭证表(挂载号,层号,路径摘要,凭证号,状态,时刻,载荷) "
            "VALUES (?,?,?,?,?,?,?)",
            (b["挂载号"], la, "p-foreign", "ovv-neighbor", "在用",
             "2026-01-01T00:00:00Z", "{}"),
        )
        c.commit()
    v = client.get("/载界验").json()
    assert v["valid"] is False
    assert any("邻挂" in x for x in v["issues"]), v
