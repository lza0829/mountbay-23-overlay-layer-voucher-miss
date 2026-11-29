"""叠写层凭证（23 刀口）。

同路径叠写的层号第一次已经入账；此后同路径再写必须先核到层凭证，
不得凭证空着就悄悄另开一层、卸挂时层号对不上。

拍板（主裁决勿翻硬拒/写时复制，本刀口只收层凭证）：

* **同票层凭证臂** —— 再写与凭证同笔。首次叠写成功同票落下
  挂载号、层号、路径摘要、凭证时刻；此后同路径再写必须先消化凭证；
  抠凭证后再写整拒（错码「叠写凭证空」），层号集合不得变大。
* （未选）缺口开层臂 —— 允许再写另开层但钉缺口。不取：层号集合必须
  盯得住，唯一层灯不许在无凭证时亮绿。

硬约束〔23〕：

* 正文与凭证补登抢锁失败闭：补登与写路径抢同一把叠写闸，抢不到即 409；
* 邻挂凭证禁开层：凭证按挂载号 + 路径摘要收口，别挂的凭证不算数；
* 半截凭证撤回：凭证已写层未提交即同笔回滚；闸口遇半截凭证先撤再写；
* 卸挂清层带走凭证层号：卸载同票把凭证置 ``已撤``，清层清单带凭证层号。

只读核证〔23〕交回：挂载号、层号、路径摘要、凭证有无、唯一层灯、核对位。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from app.db import 连接

启用 = True

凭证前缀 = "ovv-"
凭证在用 = "在用"
凭证已撤 = "已撤"

层在用 = "在用"  # 与 tip_05 叠写层账状态同值；本模块不反向依赖写路径

错码_凭证空 = "叠写凭证空"
臂 = "同票层凭证臂"

灯_绿 = "绿"
灯_灭 = "灭"


class 并发冲突(Exception):
    """正文与凭证补登抢锁——失败闭，不落半截。"""


def 此刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 表名() -> str:
    return "叠写层凭证表"


def 新凭证号() -> str:
    return 凭证前缀 + uuid.uuid4().hex[:12]


def 路径折叠(路径: Any) -> str:
    """路径摘要 = 首次写折叠值：对目标路径取折叠摘要，跨再写稳定。"""

    摘 = hashlib.sha256(str(路径 or "").encode("utf-8")).hexdigest()
    return "p-" + 摘[:12]


# ---------------------------------------------------------------------------
# 闸内原语（调用方持叠写闸、与正文同事务）
# ---------------------------------------------------------------------------


def 取在用凭证(
    c: sqlite3.Connection, 挂载号: str, 路径摘要: str | None = None
) -> sqlite3.Row | None:
    """凭证只认本挂载（邻挂凭证禁开层）；给摘要时同路径收口。"""

    if 路径摘要 is None:
        return c.execute(
            "SELECT * FROM 叠写层凭证表 WHERE 挂载号=? AND 状态=? "
            "ORDER BY 编号 DESC LIMIT 1",
            (挂载号, 凭证在用),
        ).fetchone()
    return c.execute(
        "SELECT * FROM 叠写层凭证表 WHERE 挂载号=? AND 路径摘要=? AND 状态=? "
        "ORDER BY 编号 DESC LIMIT 1",
        (挂载号, 路径摘要, 凭证在用),
    ).fetchone()


def 落凭证(
    c: sqlite3.Connection,
    *,
    挂载号: str,
    层号: str,
    路径摘要: str,
    首写尝试: str = "",
    补登: bool = False,
) -> sqlite3.Row:
    """首次叠写成功同票落凭证：挂载号、层号、路径摘要、凭证时刻一笔落。"""

    vid = 新凭证号()
    载荷 = {"首写尝试": 首写尝试, "近消化尝试": 首写尝试, "消化数": 0}
    if 补登:
        载荷["补登"] = True
    c.execute(
        "INSERT INTO 叠写层凭证表(挂载号,层号,路径摘要,凭证号,状态,时刻,载荷) "
        "VALUES (?,?,?,?,?,?,?)",
        (挂载号, 层号, 路径摘要, vid, 凭证在用, 此刻(), json.dumps(载荷, ensure_ascii=False)),
    )
    return c.execute("SELECT * FROM 叠写层凭证表 WHERE 凭证号=?", (vid,)).fetchone()


def 消化凭证(c: sqlite3.Connection, 凭证号: str, 写尝试号: str) -> None:
    """同路径再写先消化凭证：核到后把这笔写尝试同票记进凭证载荷。"""

    row = c.execute(
        "SELECT * FROM 叠写层凭证表 WHERE 凭证号=?", (凭证号,)
    ).fetchone()
    if row is None:
        return
    try:
        载荷 = json.loads(row["载荷"] or "{}")
    except ValueError:
        载荷 = {}
    载荷["近消化尝试"] = 写尝试号
    载荷["消化数"] = int(载荷.get("消化数") or 0) + 1
    c.execute(
        "UPDATE 叠写层凭证表 SET 载荷=? WHERE 凭证号=?",
        (json.dumps(载荷, ensure_ascii=False), 凭证号),
    )


def 撤半截凭证(c: sqlite3.Connection, 挂载号: str) -> list[str]:
    """半截凭证撤回：凭证在用但所钉层已不在本挂载在用层里 → 同笔撤回。"""

    rows = c.execute(
        "SELECT * FROM 叠写层凭证表 WHERE 挂载号=? AND 状态=?",
        (挂载号, 凭证在用),
    ).fetchall()
    撤回: list[str] = []
    for v in rows:
        lay = c.execute(
            "SELECT 状态 FROM 叠写层账 WHERE 层号=? AND 挂载号=?",
            (v["层号"], 挂载号),
        ).fetchone()
        if lay is not None and lay["状态"] == 层在用:
            continue
        c.execute(
            "UPDATE 叠写层凭证表 SET 状态=? WHERE 凭证号=?",
            (凭证已撤, v["凭证号"]),
        )
        撤回.append(v["凭证号"])
    return 撤回


def 卸载撤凭证(c: sqlite3.Connection, 挂载号: str) -> list[dict]:
    """卸挂清层带走凭证层号：与卸载同事务把在用凭证置已撤。"""

    rows = c.execute(
        "SELECT * FROM 叠写层凭证表 WHERE 挂载号=? AND 状态=?",
        (挂载号, 凭证在用),
    ).fetchall()
    out = [{"凭证号": v["凭证号"], "层号": v["层号"]} for v in rows]
    c.execute(
        "UPDATE 叠写层凭证表 SET 状态=? WHERE 挂载号=? AND 状态=?",
        (凭证已撤, 挂载号, 凭证在用),
    )
    return out


# ---------------------------------------------------------------------------
# 核证（只读）
# ---------------------------------------------------------------------------


def _在用层集(c: sqlite3.Connection, 挂载号: str) -> list[sqlite3.Row]:
    return c.execute(
        "SELECT * FROM 叠写层账 WHERE 挂载号=? AND 状态=? "
        "ORDER BY 建时 DESC, rowid DESC",
        (挂载号, 层在用),
    ).fetchall()


def _在用凭证集(c: sqlite3.Connection, 挂载号: str) -> list[sqlite3.Row]:
    return c.execute(
        "SELECT * FROM 叠写层凭证表 WHERE 挂载号=? AND 状态=? ORDER BY 编号 DESC",
        (挂载号, 凭证在用),
    ).fetchall()


def 核证行(c: sqlite3.Connection, 挂载号: str) -> dict:
    """只读核证〔23〕：挂载号、层号、路径摘要、凭证有无、唯一层灯、核对位。"""

    m = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (挂载号,)).fetchone()
    层集 = _在用层集(c, 挂载号)
    票集 = _在用凭证集(c, 挂载号)
    曾有票 = c.execute(
        "SELECT 1 FROM 叠写层凭证表 WHERE 挂载号=? LIMIT 1", (挂载号,)
    ).fetchone()
    曾有层 = c.execute(
        "SELECT 1 FROM 叠写层账 WHERE 挂载号=? LIMIT 1", (挂载号,)
    ).fetchone()

    期望摘要 = 路径折叠(m["目标路径"]) if m is not None else ""
    层号 = 层集[0]["层号"] if 层集 else ""
    票 = 票集[0] if 票集 else None
    凭证有无 = 票 is not None

    灯绿 = (
        len(层集) == 1
        and len(票集) == 1
        and 票 is not None
        and 票["层号"] == 层号
        and 票["路径摘要"] == 期望摘要
    )
    判废 = (
        len(层集) > 1
        or len(票集) > 1
        or (len(层集) == 1 and not 灯绿)
        or (len(层集) == 0 and 凭证有无)
    )
    if 曾有票 and not 凭证有无:
        凭证态 = 凭证已撤
    elif 凭证有无:
        凭证态 = 凭证在用
    else:
        凭证态 = "无"
    return {
        "挂载号": 挂载号,
        "层号": 层号,
        "层集合": [l["层号"] for l in 层集],
        "路径摘要": 票["路径摘要"] if 票 is not None else 期望摘要,
        "期望摘要": 期望摘要,
        "凭证号": 票["凭证号"] if 票 is not None else "",
        "凭证有无": 凭证有无,
        "凭证态": 凭证态,
        "凭证时刻": 票["时刻"] if 票 is not None else "",
        "唯一层灯": 灯_绿 if 灯绿 else 灯_灭,
        "核对位": not 判废,
        "判废": 判废,
        "挂载状态": m["状态"] if m is not None else "不在",
        "曾有": bool(曾有票 or 曾有层),
    }


def 本挂载问题(c: sqlite3.Connection, 挂载号: str) -> list[str]:
    """单挂载的凭证不变量；叠写检与载界验共用。"""

    issues: list[str] = []
    m = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (挂载号,)).fetchone()
    if m is None:
        return issues
    期望 = 路径折叠(m["目标路径"])
    层集 = _在用层集(c, 挂载号)
    票集 = _在用凭证集(c, 挂载号)

    for l in 层集:
        if not any(
            v["层号"] == l["层号"] and v["路径摘要"] == 期望 for v in 票集
        ):
            issues.append(f"{l['层号']} {错码_凭证空}：在用层无层凭证")
    for v in 票集:
        lay = c.execute(
            "SELECT * FROM 叠写层账 WHERE 层号=?", (v["层号"],)
        ).fetchone()
        if lay is None:
            issues.append(f"{v['凭证号']} 半截凭证未撤回（层 {v['层号']} 不在）")
        else:
            if lay["挂载号"] != 挂载号:
                issues.append(
                    f"{v['凭证号']} 邻挂凭证禁开层（层 {v['层号']} 属 {lay['挂载号']}）"
                )
            elif lay["状态"] != 层在用 and m["状态"] == "已挂":
                issues.append(f"{v['凭证号']} 半截凭证未撤回（层 {v['层号']} 已删）")
        if m["状态"] != "已挂":
            issues.append(f"{v['凭证号']} 卸挂清层未带走凭证层号 {v['层号']}")
    if len(层集) > 1:
        issues.append(
            f"{挂载号} 在用层 {len(层集)} 个：第二层号而凭证仍指第一层判废"
        )
    if len(票集) > 1:
        issues.append(f"{挂载号} 在用凭证 {len(票集)} 张：层凭证落点不唯一")
    return issues


def 审计(c: sqlite3.Connection) -> list[str]:
    """载界验并入的凭证总核：逐挂载核 + 孤儿凭证。"""

    issues: list[str] = []
    挂载号集 = {
        r["挂载号"] for r in c.execute("SELECT 挂载号 FROM 挂载账").fetchall()
    }
    for mid in sorted(挂载号集):
        issues.extend(本挂载问题(c, mid))
    for v in c.execute(
        "SELECT * FROM 叠写层凭证表 WHERE 状态=?", (凭证在用,)
    ).fetchall():
        if v["挂载号"] not in 挂载号集:
            issues.append(f"{v['凭证号']} 凭证挂在不存在的挂载 {v['挂载号']}")
    return issues


def 查现场(conn: sqlite3.Connection, 键: str | None = None) -> dict:
    """GET /核证/叠写凭证：只读核证，交回核证行与层集合。"""

    rows: list[dict] = []
    for r in conn.execute("SELECT 挂载号 FROM 挂载账 ORDER BY 申请时").fetchall():
        row = 核证行(conn, r["挂载号"])
        if row["曾有"]:
            rows.append(row)
    if 键:
        rows = [r for r in rows if 键 in str(list(r.values()))]
    证明 = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM 叠写层凭证表 ORDER BY 编号 DESC LIMIT 40"
        ).fetchall()
    ]
    层集合 = sorted({l for r in rows for l in r["层集合"]})
    issues = 审计(conn)
    return {
        "kind": "overlay-voucher",
        "nn": "23",
        "arm": 臂,
        "错码": 错码_凭证空,
        "闸口": "叠写后再写放行",
        "rows": rows,
        "层集合": 层集合,
        "叠写凭证数": sum(1 for p in 证明 if p.get("状态") == 凭证在用),
        "证明": 证明,
        "issues": issues,
        "valid": not issues,
    }


# ---------------------------------------------------------------------------
# 凭证补登（与正文抢同一闸，失败闭）
# ---------------------------------------------------------------------------


def _补登_持闸(c: sqlite3.Connection, 挂载号: str) -> str:
    m = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (挂载号,)).fetchone()
    if m is None or m["状态"] != "已挂":
        return ""
    层集 = _在用层集(c, 挂载号)
    if not 层集:
        return ""  # 补登只钉已有层，禁开层
    层号 = 层集[0]["层号"]
    摘要 = 路径折叠(m["目标路径"])
    已有 = 取在用凭证(c, 挂载号, 摘要)
    if 已有 is not None and 已有["层号"] == 层号:
        return 已有["凭证号"]
    撤半截凭证(c, 挂载号)
    return 落凭证(
        c, 挂载号=挂载号, 层号=层号, 路径摘要=摘要, 首写尝试="补登", 补登=True
    )["凭证号"]


def 登记证明(conn: sqlite3.Connection | None = None, 挂载号: str = "", **_: Any) -> str:
    """凭证补登：为已在用层补登层凭证；与写路径抢同一叠写闸，失败闭。

    返回凭证号；抢不到闸抛 ``并发冲突``（调用方映 409）；无层可钉返回 ""。
    """

    if not 挂载号:
        return ""
    if conn is not None:
        return _补登_持闸(conn, 挂载号)
    from app.modules import tip_05_ro_overlay_write as 叠写

    try:
        with 叠写.叠写闸(挂载号):
            with 连接() as c:
                with 叠写.写事务(c):
                    vid = _补登_持闸(c, 挂载号)
                    c.commit()
                    return vid
    except 叠写.并发冲突 as e:
        raise 并发冲突(str(e)) from e


def 巡检包(payload: dict | None = None) -> dict:
    """POST /核证/叠写凭证/巡检：找出有层无票的挂载补登；抢锁失败闭。"""

    payload = payload or {}
    目标 = payload.get("挂载号") or ""
    with 连接() as c:
        ids = [
            r["挂载号"]
            for r in c.execute(
                "SELECT DISTINCT 挂载号 FROM 叠写层账 WHERE 状态=?", (层在用,)
            ).fetchall()
        ]
    if 目标:
        ids = [i for i in ids if i == 目标]

    补登: list[dict] = []
    for mid in ids:
        with 连接() as c:
            m = c.execute(
                "SELECT * FROM 挂载账 WHERE 挂载号=?", (mid,)
            ).fetchone()
            层集 = _在用层集(c, mid)
            票 = 取在用凭证(c, mid, 路径折叠(m["目标路径"])) if m else None
        if not 层集:
            continue
        if 票 is not None and 票["层号"] == 层集[0]["层号"]:
            补登.append({"挂载号": mid, "态": "已在票", "凭证号": 票["凭证号"]})
            continue
        try:
            vid = 登记证明(None, 挂载号=mid)
            补登.append({"挂载号": mid, "态": "已补登", "凭证号": vid})
        except 并发冲突:
            补登.append(
                {"挂载号": mid, "态": "失败闭", "detail": "正文与凭证补登抢锁，失败闭"}
            )
    return {
        "kind": "overlay-voucher",
        "nn": "23",
        "arm": 臂,
        "错码": 错码_凭证空,
        "linked": True,
        "enforce": True,
        "补登": 补登,
        "valid": all(x["态"] != "失败闭" for x in 补登),
    }


def 叠写后再写放行(conn: sqlite3.Connection | None, 键: str = "") -> bool:
    """探针：同路径再写是否放行——有层就必须核得到本挂载层凭证。"""

    if conn is None or not 键:
        return True
    m = conn.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (键,)).fetchone()
    if m is None:
        return False
    层集 = _在用层集(conn, 键)
    if not 层集:
        return True
    票 = 取在用凭证(conn, 键, 路径折叠(m["目标路径"]))
    return 票 is not None and 票["层号"] == 层集[0]["层号"]


# ---------------------------------------------------------------------------
# 建表
# ---------------------------------------------------------------------------


def 初始化(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 叠写层凭证表 ("
        "编号 INTEGER PRIMARY KEY AUTOINCREMENT, "
        "挂载号 TEXT, 层号 TEXT, 路径摘要 TEXT, 凭证号 TEXT, 状态 TEXT, "
        "时刻 TEXT NOT NULL DEFAULT '', "
        "载荷 TEXT NOT NULL DEFAULT '{}')"
    )
    cols = {r[1] for r in conn.execute("PRAGMA table_info(叠写层凭证表)").fetchall()}
    for 列 in ("挂载号", "层号", "路径摘要", "凭证号", "状态"):
        if 列 not in cols:
            conn.execute(f"ALTER TABLE 叠写层凭证表 ADD COLUMN {列} TEXT")
