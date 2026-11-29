"""23 叠写层凭证 · 开层缺口叠（负例）。

抠凭证后再写：按拍板的同票层凭证臂收口——整拒（错码「叠写凭证空」），
层号集合不得变大；层号集合变不变、唯一层灯是否仍绿，分开盯。
"""

from __future__ import annotations

import json
import sqlite3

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


def 抠凭证(mid):
    with 直接库() as c:
        c.execute("DELETE FROM 叠写层凭证表 WHERE 挂载号=?", (mid,))
        c.commit()


def test_负例夹具与删证明场景对齐():
    fx = 读夹具23("开层缺口叠")
    assert fx["fixture"] == "23-overlay-layer-voucher"
    assert fx["lock"] == "layer-voucher"
    assert fx["arm"] == "同票层凭证臂"
    assert fx["错码"] == "叠写凭证空"
    assert fx["expect"]["gap_status"] == 409
    assert fx["expect"]["layer_set_after"] == [fx["layer_id"]]
    bf = json.loads(
        (夹具目录23.parent / "bf23_删证明夹具.json").read_text(encoding="utf-8")
    )
    assert bf["scene"] == "delete-proof-then-rewrite"
    assert fx["steps"] == bf["steps"]


def test_抠凭证后再写整拒_层号集合不变_灯灭(client, monkeypatch):
    fx = 读夹具23("开层缺口叠")
    物化(fx, monkeypatch)
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow", 目标=fx["target"])
    mid = m["挂载号"]

    r1 = client.post(f"/mnt/{mid}/write-try", json={"内容": "首写"})
    assert r1.status_code == fx["expect"]["first_status"], r1.text
    assert r1.json()["layer_id"] == fx["layer_id"]

    抠凭证(mid)

    r2 = client.post(f"/mnt/{mid}/write-try", json={"内容": "第二枪"})
    assert r2.status_code == fx["expect"]["gap_status"], r2.text
    body = r2.json()
    assert body["错码"] == fx["expect"]["gap_error"] == "叠写凭证空"
    assert body["try_ok"] is False
    assert body["结果"] == "拒绝"
    assert "叠写凭证空" in body["detail"]
    assert "layer_id" not in body  # 整拒不带层号

    # 层号集合变不变：不变——不得另开新层
    layers = client.get("/叠写层账").json()
    assert {x["层号"] for x in layers} == set(fx["expect"]["layer_set_after"])
    assert len(layers) == 1

    # 拒绝也留痕：尝试账带拒绝记录且不带层号
    ledger = client.get("/写尝试账", params={"挂载号": mid}).json()
    assert len(ledger) == 2
    assert ledger[0]["结果"] == "拒绝"
    assert ledger[0]["层号"] == ""
    assert "叠写凭证空" in ledger[0]["说明"]

    # 唯一层灯是否仍绿：灭——与层号集合分开盯
    row, 现场 = 核证行(client, mid)
    assert row["凭证有无"] is False
    assert row["唯一层灯"] == fx["expect"]["unique_light"] == "灭"
    assert row["核对位"] is False
    assert row["判废"] is True
    assert 现场["层集合"] == fx["expect"]["layer_set_after"]
    assert 现场["valid"] is False

    probe = client.get(f"/mnt/{mid}/overlay").json()
    assert probe["valid"] is False
    assert probe["凭证有无"] is False
    assert probe["唯一层灯"] == "灭"
    assert probe["layer_id"] == fx["layer_id"]

    audit = client.get("/载界验").json()
    assert audit["valid"] is False
    assert any("叠写凭证空" in x for x in audit["issues"]), audit


def test_缺口巡检补登后再写仍同层(client, monkeypatch):
    fx = 读夹具23("开层缺口叠")
    物化(fx, monkeypatch)
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow", 目标=fx["target"])
    mid = m["挂载号"]
    client.post(f"/mnt/{mid}/write-try", json={"内容": "首写"})
    抠凭证(mid)

    巡 = client.post("/核证/叠写凭证/巡检", json={})
    assert 巡.status_code == 200
    补登 = [x for x in 巡.json()["补登"] if x["挂载号"] == mid]
    assert 补登 and 补登[0]["态"] == "已补登"
    assert 补登[0]["凭证号"].startswith("ovv-")

    # 补登只钉已有层，禁开层：层号集合仍不变
    r = client.post(f"/mnt/{mid}/write-try", json={"内容": "补票后再写"})
    assert r.status_code == 200, r.text
    assert r.json()["layer_id"] == fx["layer_id"]
    layers = client.get("/叠写层账").json()
    assert {x["层号"] for x in layers} == {fx["layer_id"]}

    row, _ = 核证行(client, mid)
    assert row["凭证有无"] is True
    assert row["唯一层灯"] == "绿"
    assert row["核对位"] is True
    assert client.get("/载界验").json()["valid"] is True


def test_第二层号而凭证仍指第一层判废(client, monkeypatch):
    fx = 读夹具23("开层缺口叠")
    物化(fx, monkeypatch)
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow", 目标=fx["target"])
    mid = m["挂载号"]
    client.post(f"/mnt/{mid}/write-try", json={"内容": "首写"})

    # 栽出第二层（凭证仍指第一层）：判废
    with 直接库() as c:
        c.execute(
            "INSERT INTO 叠写层账(层号, 挂载号, 内容, 状态, 建时, 删时, write_try_id) "
            "VALUES ('ovl-gap-0002', ?, '私开第二层', '在用', "
            "'2026-01-01T00:00:00Z', '', '')",
            (mid,),
        )
        c.commit()

    row, 现场 = 核证行(client, mid)
    assert row["核对位"] is False
    assert row["判废"] is True
    assert row["唯一层灯"] == "灭"
    assert set(row["层集合"]) == {"ovl-gap-0001", "ovl-gap-0002"}

    audit = client.get("/载界验").json()
    assert audit["valid"] is False
    assert any("判废" in x for x in audit["issues"]), audit

    # 禁双写：凭证钉第一层、在用层已两张，再写整拒且不得再开第三层
    r = client.post(f"/mnt/{mid}/write-try", json={"内容": "趁乱再写"})
    assert r.status_code == 409
    assert r.json()["错码"] == "叠写凭证空"
    with 直接库() as c:
        n = c.execute(
            "SELECT COUNT(*) n FROM 叠写层账 WHERE 挂载号=? AND 状态='在用'", (mid,)
        ).fetchone()["n"]
        assert n == 2


def test_卸挂清层未带走凭证判废(client, monkeypatch):
    """卸挂清层带走凭证层号是指纹：凭证漏撤仍在用必须被抓。"""

    fx = 读夹具23("开层缺口叠")
    物化(fx, monkeypatch)
    ns = 建名空间(client)
    m = 建挂载(client, ns, 只读=True, 策略="cow", 目标=fx["target"])
    mid = m["挂载号"]
    client.post(f"/mnt/{mid}/write-try", json={"内容": "待卸"})
    u = client.post(f"/mnt/{mid}/umount")
    assert u.status_code == 200
    assert u.json()["凭证层号"] == [fx["layer_id"]]
    assert client.get("/载界验").json()["valid"] is True

    # 把凭证偷改回在用：卸挂没带走凭证层号 → 判废
    with 直接库() as c:
        c.execute(
            "UPDATE 叠写层凭证表 SET 状态='在用' WHERE 凭证号=?",
            (fx["voucher_id"],),
        )
        c.commit()
    audit = client.get("/载界验").json()
    assert audit["valid"] is False
    assert any("卸挂清层未带走凭证层号" in x for x in audit["issues"]), audit

    row, _ = 核证行(client, mid)
    assert row["核对位"] is False
    assert row["唯一层灯"] == "灭"


def test_前端核证页字段与侧栏错码():
    """叠写专核页亮层号/路径摘要/凭证态/唯一层灯；页格计层集合不看徽标色。"""

    页 = (夹具目录23.parent.parent / "frontend" / "src" / "pages" / "叠写凭证.jsx").read_text(
        encoding="utf-8"
    )
    for 字段 in ("层号", "路径摘要", "凭证态", "唯一层灯", "核对位"):
        assert 字段 in 页, f"核证页缺字段 {字段}"
    assert "层集合" in 页  # 页格计数集合
    assert "叠写凭证空" in 页
    assert "徽标色" not in 页

    壳 = (夹具目录23.parent.parent / "frontend" / "src" / "App.jsx").read_text(
        encoding="utf-8"
    )
    assert "叠写凭证空" in 壳  # 侧栏叠写凭证空
