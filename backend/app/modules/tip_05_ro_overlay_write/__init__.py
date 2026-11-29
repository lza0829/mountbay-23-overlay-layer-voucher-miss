
"""只读叠写（05 刀口）。

只读挂载上发起写请求时，写结局只能是下面二者之一，且必须可核：

* ``deny`` 硬拒只读：写稳定失败，**不得**出现叠写层号；
* ``cow``  写时复制：写成功，产生可查的 ``ovl-`` 叠写层号，读走上层，
  卸载时层号与挂载同票删除。

本模块负责：

* 写尝试账 ``wt-``：每一次写尝试（成功或拒绝）都留痕；
* 叠写层账 ``ovl-``：复制写产生的上层；
* 写尝试入账、叠写层创建/更新、只读标志翻转在同一事务 / 同一闸内完成，
  并发时失败闭（409），不允许出现半成功；
* ``叠写检`` 探针回传 ``readonly`` / ``try_ok`` / ``layer_id`` / ``valid``；
* ``载界验`` 对挂载账、写尝试账、叠写层账做同票核对。

23 刀口接入：首次复制写成功同票落层凭证（挂载号、层号、路径摘要、凭证时刻）；
同路径再写须先核到层凭证，抠凭证后再写整拒（错码「叠写凭证空」，
同票层凭证臂），层号集合不得变大；卸载清层同票带走凭证层号。

注意：传播列与传播语义不在本刀口内改动。
"""

from __future__ import annotations

import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from app.db import 连接
from app.modules import 叠写层凭证 as 层凭证

策略_硬拒 = "deny"
策略_复制 = "cow"
策略集 = (策略_硬拒, 策略_复制)
默认策略 = 策略_硬拒

尝试前缀 = "wt-"
层前缀 = "ovl-"

结果_成功 = "成功"
结果_拒绝 = "拒绝"

层在用 = "在用"
层已删 = "已删"


class 并发冲突(Exception):
    """写尝试与改只读（或卸载）交错——失败闭，不做半成功。"""


def 此刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 新尝试号() -> str:
    return 尝试前缀 + uuid.uuid4().hex[:12]


def 新层号() -> str:
    return 层前缀 + uuid.uuid4().hex[:12]


def 规整策略(值: Any) -> str | None:
    if 值 is None:
        return 默认策略
    v = str(值).strip().lower()
    if v in ("", "none", "null"):
        return 默认策略
    if v in 策略集:
        return v
    
    if v in ("硬拒", "硬拒只读", "拒绝", "deny-readonly", "readonly-deny"):
        return 策略_硬拒
    if v in ("复制", "写时复制", "cow", "copy-on-write", "copy_on_write"):
        return 策略_复制
    return None






_闸表锁 = threading.Lock()
_闸表: dict[str, threading.Lock] = {}


def _取锁(mount_id: str) -> threading.Lock:
    with _闸表锁:
        return _闸表.setdefault(mount_id, threading.Lock())


class 叠写闸:
    """非阻塞的挂载闸。

    写尝试与改只读并发时，后到者直接 ``并发冲突``，不会交错出半成功。
    夹具 / 测试可以直接持有此闸来验证失败闭。
    """

    def __init__(self, mount_id: str):
        self.mount_id = mount_id
        self._锁: threading.Lock | None = None

    def __enter__(self) -> "叠写闸":
        lock = _取锁(self.mount_id)
        if not lock.acquire(blocking=False):
            raise 并发冲突("写尝试与改只读并发，失败闭")
        self._锁 = lock
        return self

    def __exit__(self, *_exc: Any) -> None:
        if self._锁 is not None:
            self._锁.release()
            self._锁 = None


@contextmanager
def 写事务(c: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """BEGIN IMMEDIATE：写尝试入账与状态变更同事务。"""

    c.isolation_level = None
    c.execute("PRAGMA busy_timeout = 3000")
    c.execute("BEGIN IMMEDIATE")
    try:
        yield c
    except BaseException:
        try:
            c.rollback()
        except sqlite3.Error:
            pass
        raise







def 入账(
    c: sqlite3.Connection,
    *,
    mount_id: str,
    readonly: bool,
    policy: str,
    result: str,
    layer_id: str,
    content: str,
    note: str,
    readonly_version: int,
) -> sqlite3.Row:
    wid = 新尝试号()
    c.execute(
        """
        INSERT INTO 写尝试账(
            write_try_id, 挂载号, 只读, 策略, 结果, 层号,
            内容, 说明, 只读版本, 发起时
        ) VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        (
            wid,
            mount_id,
            1 if readonly else 0,
            policy,
            result,
            layer_id,
            content,
            note,
            int(readonly_version),
            此刻(),
        ),
    )
    return c.execute(
        "SELECT * FROM 写尝试账 WHERE write_try_id=?", (wid,)
    ).fetchone()


def 尝试体(r: sqlite3.Row, *, 含层: bool) -> dict:
    d: dict[str, Any] = {
        "write_try_id": r["write_try_id"],
        "尝试号": r["write_try_id"],
        "挂载号": r["挂载号"],
        "readonly": bool(r["只读"]),
        "只读": bool(r["只读"]),
        "策略": r["策略"],
        "结果": r["结果"],
        "try_ok": r["结果"] == 结果_成功,
        "内容": r["内容"],
        "说明": r["说明"],
        "只读版本": r["只读版本"],
        "发起时": r["发起时"],
    }
    if 含层:
        d["layer_id"] = r["层号"]
        d["层号"] = r["层号"]
    return d


def 取挂载(c: sqlite3.Connection, mount_id: str) -> sqlite3.Row | None:
    return c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (mount_id,)).fetchone()


def 取在用层(c: sqlite3.Connection, mount_id: str) -> sqlite3.Row | None:
    return c.execute(
        """
        SELECT * FROM 叠写层账
        WHERE 挂载号=? AND 状态=?
        ORDER BY 建时 DESC, rowid DESC
        LIMIT 1
        """,
        (mount_id, 层在用),
    ).fetchone()


def 取在用层集(c: sqlite3.Connection, mount_id: str) -> list[sqlite3.Row]:
    """写闸用：取全部在用层。正常态至多一张；多张即判废态，禁双写。"""

    return c.execute(
        """
        SELECT * FROM 叠写层账
        WHERE 挂载号=? AND 状态=?
        ORDER BY 建时 DESC, rowid DESC
        """,
        (mount_id, 层在用),
    ).fetchall()


def 取最近尝试(c: sqlite3.Connection, mount_id: str) -> sqlite3.Row | None:
    return c.execute(
        """
        SELECT * FROM 写尝试账
        WHERE 挂载号=?
        ORDER BY 发起时 DESC, rowid DESC
        LIMIT 1
        """,
        (mount_id,),
    ).fetchone()


def 挂载尝试(c: sqlite3.Connection, mount_id: str) -> list[sqlite3.Row]:
    return c.execute(
        """
        SELECT * FROM 写尝试账
        WHERE 挂载号=?
        ORDER BY 发起时 DESC, rowid DESC
        """,
        (mount_id,),
    ).fetchall()







def _记冲突(mount_id: str, content: str) -> sqlite3.Row | None:
    """写尝试抢闸失败也留痕；抢不到数据库则放弃（仍返回失败闭）。"""

    try:
        with 连接() as c:
            with 写事务(c):
                m = 取挂载(c, mount_id)
                if not m:
                    c.rollback()
                    return None
                r = 入账(
                    c,
                    mount_id=mount_id,
                    readonly=bool(m["只读"]),
                    policy=规整策略(m["叠写策略"]) or 默认策略,
                    result=结果_拒绝,
                    layer_id="",
                    content=content,
                    note="写尝试与改只读并发，失败闭",
                    readonly_version=int(m["只读版本"]),
                )
                c.commit()
                return r
    except (sqlite3.Error, 并发冲突):
        return None







def 发起写(mount_id: str, content: str = "", note: str = "") -> tuple[int, dict]:
    try:
        with 叠写闸(mount_id):
            return _发起写_持闸(mount_id, content, note)
    except 并发冲突:
        r = _记冲突(mount_id, content)
        body: dict[str, Any] = {
            "detail": "写尝试与改只读并发，失败闭",
            "结果": 结果_拒绝,
            "try_ok": False,
            "valid": False,
        }
        if r is not None:
            body["write_try_id"] = r["write_try_id"]
            body["尝试号"] = r["write_try_id"]
            body["readonly"] = bool(r["只读"])
            body["只读"] = bool(r["只读"])
        return 409, body


def _发起写_持闸(mount_id: str, content: str, note: str) -> tuple[int, dict]:
    with 连接() as c:
        with 写事务(c):
            m = 取挂载(c, mount_id)
            if not m:
                c.rollback()
                return 404, {"detail": "挂载不存在", "valid": False}

            version = int(m["只读版本"])
            if m["状态"] != "已挂":
                r = 入账(
                    c,
                    mount_id=mount_id,
                    readonly=bool(m["只读"]),
                    policy=规整策略(m["叠写策略"]) or 默认策略,
                    result=结果_拒绝,
                    layer_id="",
                    content=content,
                    note=note or "挂载未挂载，写尝试拒绝",
                    readonly_version=version,
                )
                c.commit()
                return 409, 尝试体(r, 含层=False)

            readonly = bool(m["只读"])
            policy = 规整策略(m["叠写策略"])
            if policy is None:
                c.rollback()
                return 500, {"detail": "挂载叠写策略非法", "valid": False}

            
            fresh = 取挂载(c, mount_id)
            if fresh is None or int(fresh["只读版本"]) != version:
                c.rollback()
                return 409, {"detail": "只读标志已翻转，写尝试失败闭", "valid": False}

            if not readonly:
                
                r = 入账(
                    c,
                    mount_id=mount_id,
                    readonly=False,
                    policy=policy,
                    result=结果_成功,
                    layer_id="",
                    content=content,
                    note=note or "可写挂载直写",
                    readonly_version=version,
                )
                c.commit()
                return 200, 尝试体(r, 含层=True)

            if policy == 策略_硬拒:
                
                r = 入账(
                    c,
                    mount_id=mount_id,
                    readonly=True,
                    policy=policy,
                    result=结果_拒绝,
                    layer_id="",
                    content=content,
                    note=note or "只读硬拒：写稳定失败，不产生叠写层号",
                    readonly_version=version,
                )
                c.commit()
                return 403, 尝试体(r, 含层=False)


            层集 = 取在用层集(c, mount_id)
            摘要 = 层凭证.路径折叠(m["目标路径"])
            if not 层集:

                层凭证.撤半截凭证(c, mount_id)
                layer_id = 新层号()
                c.execute(
                    """
                    INSERT INTO 叠写层账(层号, 挂载号, 内容, 状态, 建时, 删时, write_try_id)
                    VALUES (?,?,?,?,?, '', '')
                    """,
                    (layer_id, mount_id, content, 层在用, 此刻()),
                )
                r = 入账(
                    c,
                    mount_id=mount_id,
                    readonly=True,
                    policy=policy,
                    result=结果_成功,
                    layer_id=layer_id,
                    content=content,
                    note=note or "写时复制：写成功，读走上层",
                    readonly_version=version,
                )
                c.execute(
                    "UPDATE 叠写层账 SET 内容=?, write_try_id=? WHERE 层号=?",
                    (content, r["write_try_id"], layer_id),
                )

                层凭证.落凭证(
                    c,
                    挂载号=mount_id,
                    层号=layer_id,
                    路径摘要=摘要,
                    首写尝试=r["write_try_id"],
                )
                c.commit()
                return 200, 尝试体(r, 含层=True)

            if len(层集) > 1:

                r = 入账(
                    c,
                    mount_id=mount_id,
                    readonly=True,
                    policy=policy,
                    result=结果_拒绝,
                    layer_id="",
                    content=content,
                    note="叠写凭证空：在用层不唯一，判废，禁双写",
                    readonly_version=version,
                )
                c.commit()
                body = 尝试体(r, 含层=False)
                body["错码"] = 层凭证.错码_凭证空
                body["detail"] = "叠写凭证空：在用层不唯一，判废，禁双写"
                body["valid"] = False
                return 409, body

            layer_id = 层集[0]["层号"]

            票 = 层凭证.取在用凭证(c, mount_id, 摘要)
            if 票 is None or 票["层号"] != layer_id:
                r = 入账(
                    c,
                    mount_id=mount_id,
                    readonly=True,
                    policy=policy,
                    result=结果_拒绝,
                    layer_id="",
                    content=content,
                    note="叠写凭证空：同路径再写未核到层凭证，整拒（同票层凭证臂）",
                    readonly_version=version,
                )
                c.commit()
                body = 尝试体(r, 含层=False)
                body["错码"] = 层凭证.错码_凭证空
                body["detail"] = "叠写凭证空：同路径再写未核到层凭证，整拒"
                body["valid"] = False
                return 409, body

            r = 入账(
                c,
                mount_id=mount_id,
                readonly=True,
                policy=policy,
                result=结果_成功,
                layer_id=layer_id,
                content=content,
                note=note or "写时复制：写成功，读走上层",
                readonly_version=version,
            )
            c.execute(
                "UPDATE 叠写层账 SET 内容=?, write_try_id=? WHERE 层号=?",
                (content, r["write_try_id"], layer_id),
            )

            层凭证.消化凭证(c, 票["凭证号"], r["write_try_id"])
            c.commit()
            return 200, 尝试体(r, 含层=True)







def 改只读(mount_id: str, readonly: bool) -> tuple[int, dict]:
    try:
        with 叠写闸(mount_id):
            return _改只读_持闸(mount_id, readonly)
    except 并发冲突:
        return 409, {
            "detail": "写尝试与改只读并发，失败闭",
            "valid": False,
        }


def _改只读_持闸(mount_id: str, readonly: bool) -> tuple[int, dict]:
    with 连接() as c:
        with 写事务(c):
            m = 取挂载(c, mount_id)
            if not m:
                c.rollback()
                return 404, {"detail": "挂载不存在", "valid": False}
            if m["状态"] != "已挂":
                c.rollback()
                return 409, {"detail": "仅已挂可改只读", "valid": False}

            current = bool(m["只读"])
            if current == bool(readonly):
                c.rollback()
                return 200, _挂载体(m)

            if not readonly and 取在用层(c, mount_id) is not None:
                
                c.rollback()
                return 409, {
                    "detail": "存在叠写层，禁止翻转可写，失败闭",
                    "valid": False,
                }

            version = int(m["只读版本"])
            cur = c.execute(
                """
                UPDATE 挂载账
                SET 只读=?, 只读版本=只读版本+1
                WHERE 挂载号=? AND 只读版本=?
                """,
                (1 if readonly else 0, mount_id, version),
            )
            if cur.rowcount != 1:
                c.rollback()
                return 409, {"detail": "只读标志并发变更，失败闭", "valid": False}

            c.commit()
            fresh = c.execute(
                "SELECT * FROM 挂载账 WHERE 挂载号=?", (mount_id,)
            ).fetchone()
            return 200, _挂载体(fresh)


def _挂载体(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["readonly"] = bool(r["只读"])
    d["layer_id"] = ""
    d["层号"] = ""
    return d







def 叠写检(mount_id: str) -> tuple[int, dict]:
    with 连接() as c:
        m = 取挂载(c, mount_id)
        if not m:
            return 404, {"detail": "挂载不存在", "valid": False}

        layer = 取在用层(c, mount_id)
        latest = 取最近尝试(c, mount_id)
        attempts = 挂载尝试(c, mount_id)
        issues = _本挂载问题(c, m, layer, attempts)
        issues += 层凭证.本挂载问题(c, mount_id)
        凭证行 = 层凭证.核证行(c, mount_id)

        layer_id = layer["层号"] if layer is not None else ""
        body = {

            "readonly": bool(m["只读"]),
            "try_ok": (latest["结果"] == 结果_成功) if latest is not None else False,
            "layer_id": layer_id,
            "valid": not issues,

            "只读": bool(m["只读"]),
            "层号": layer_id,
            "挂载号": mount_id,
            "策略": 规整策略(m["叠写策略"]) or 默认策略,
            "挂载状态": m["状态"],
            "write_try_id": latest["write_try_id"] if latest is not None else "",
            "尝试号": latest["write_try_id"] if latest is not None else "",
            "写尝试数": len(attempts),
            "结果": latest["结果"] if latest is not None else "",

            "路径摘要": 凭证行["路径摘要"],
            "凭证号": 凭证行["凭证号"],
            "凭证有无": 凭证行["凭证有无"],
            "凭证态": 凭证行["凭证态"],
            "唯一层灯": 凭证行["唯一层灯"],
            "核对位": 凭证行["核对位"],
            "issues": issues,
        }
        return 200, body


def _本挂载问题(
    c: sqlite3.Connection,
    m: sqlite3.Row,
    layer: sqlite3.Row | None,
    attempts: list[sqlite3.Row],
) -> list[str]:
    issues: list[str] = []
    mount_id = m["挂载号"]
    policy = 规整策略(m["叠写策略"])
    if policy is None:
        issues.append(f"{mount_id} 叠写策略非法")
        policy = 默认策略

    if m["状态"] != "已挂" and layer is not None:
        issues.append(f"{mount_id} 已卸但仍存在在用叠写层 {layer['层号']}")

    if layer is not None and not m["只读"] and m["状态"] == "已挂":
        issues.append(f"{mount_id} 叠写层 {layer['层号']} 存在但挂载非只读")

    if policy == 策略_硬拒 and layer is not None:
        issues.append(f"{mount_id} 硬拒只读却出现叠写层 {layer['层号']}")

    layer_map = {
        r["层号"]: r
        for r in c.execute(
            "SELECT * FROM 叠写层账 WHERE 挂载号=?", (mount_id,)
        ).fetchall()
    }

    for a in attempts:
        wid = a["write_try_id"]
        if a["结果"] == 结果_拒绝 and a["层号"]:
            issues.append(f"{wid} 拒绝尝试却带层号 {a['层号']}")
        if a["结果"] == 结果_成功 and not a["只读"] and a["层号"]:
            issues.append(f"{wid} 可写成功不应带层号 {a['层号']}")
        if a["结果"] != 结果_成功 or not a["只读"]:
            continue
        ap = 规整策略(a["策略"]) or 默认策略
        if ap == 策略_硬拒:
            issues.append(f"{wid} 硬拒只读出现成功写尝试")
            continue
        if not a["层号"]:
            issues.append(f"{wid} 复制成功缺少层号")
            continue
        lay = layer_map.get(a["层号"])
        if lay is None:
            if m["状态"] == "已挂":
                issues.append(f"{wid} 层号 {a['层号']} 不可查")
            continue
        if lay["状态"] != 层在用 and m["状态"] == "已挂":
            issues.append(f"{wid} 层号 {a['层号']} 已删但挂载仍在")
        if lay["挂载号"] != mount_id:
            issues.append(f"{wid} 层号 {a['层号']} 归属错挂载")

    if layer is not None:
        if not any(
            a["结果"] == 结果_成功 and a["层号"] == layer["层号"] for a in attempts
        ):
            issues.append(f"{layer['层号']} 无对应成功写尝试账")
    return issues







def 读挂载(mount_id: str) -> tuple[int, dict]:
    with 连接() as c:
        m = 取挂载(c, mount_id)
        if not m:
            return 404, {"detail": "挂载不存在", "valid": False}
        if m["状态"] != "已挂":
            return 409, {"detail": "仅已挂可读", "valid": False}
        layer = 取在用层(c, mount_id)
        if layer is not None:
            return 200, {
                "挂载号": mount_id,
                "readonly": bool(m["只读"]),
                "只读": bool(m["只读"]),
                "layer_id": layer["层号"],
                "层号": layer["层号"],
                "内容": layer["内容"],
                "来源": "叠写层",
                "valid": True,
            }
        return 200, {
            "挂载号": mount_id,
            "readonly": bool(m["只读"]),
            "只读": bool(m["只读"]),
            "layer_id": "",
            "层号": "",
            "内容": m["基础内容"],
            "来源": "底层",
            "valid": True,
        }







def 卸载(mount_id: str) -> tuple[int, dict]:
    try:
        with 叠写闸(mount_id):
            return _卸载_持闸(mount_id)
    except 并发冲突:
        return 409, {"detail": "写尝试与卸载并发，失败闭", "valid": False}


def _卸载_持闸(mount_id: str) -> tuple[int, dict]:
    with 连接() as c:
        with 写事务(c):
            m = 取挂载(c, mount_id)
            if not m:
                c.rollback()
                return 404, {"detail": "挂载不存在", "valid": False}
            if m["状态"] != "已挂":
                c.rollback()
                return 400, {"detail": "已非已挂", "valid": False}

            busy = c.execute(
                "SELECT COUNT(*) n FROM 忙点闸 WHERE 挂载号=? AND 状态='占用'",
                (mount_id,),
            ).fetchone()["n"]
            if busy:
                c.rollback()
                return 409, {
                    "detail": f"忙点占用中({busy})，拒绝卸载",
                    "valid": False,
                }

            删除层号, 撤回凭证 = 卸载清层(c, mount_id)
            c.execute(
                "UPDATE 挂载账 SET 状态='已卸', 卸载时=? WHERE 挂载号=?",
                (此刻(), mount_id),
            )
            c.commit()
            r = c.execute(
                "SELECT * FROM 挂载账 WHERE 挂载号=?", (mount_id,)
            ).fetchone()
            d = dict(r)
            d["readonly"] = bool(r["只读"])
            d["layer_id"] = ""
            d["层号"] = ""
            d["删除层号"] = 删除层号
            d["撤回凭证"] = [x["凭证号"] for x in 撤回凭证]
            d["凭证层号"] = [x["层号"] for x in 撤回凭证]
            d["valid"] = True
            return 200, d


def 卸载清层(c: sqlite3.Connection, mount_id: str) -> tuple[list[str], list[dict]]:
    """把该挂载在用的 ovl- 层置为已删，同票把层凭证置已撤。

    返回 (删除层号, 撤回凭证)；卸挂清层带走凭证层号，两单同事务。
    """

    rows = c.execute(
        "SELECT 层号 FROM 叠写层账 WHERE 挂载号=? AND 状态=?",
        (mount_id, 层在用),
    ).fetchall()
    ids = [r["层号"] for r in rows]
    c.execute(
        "UPDATE 叠写层账 SET 状态=?, 删时=? WHERE 挂载号=? AND 状态=?",
        (层已删, 此刻(), mount_id, 层在用),
    )
    撤回 = 层凭证.卸载撤凭证(c, mount_id)
    return ids, 撤回







def 载界审计(c: sqlite3.Connection) -> tuple[list[str], dict]:
    mounts = [dict(r) for r in c.execute("SELECT * FROM 挂载账").fetchall()]
    attempts = [dict(r) for r in c.execute("SELECT * FROM 写尝试账").fetchall()]
    layers = [dict(r) for r in c.execute("SELECT * FROM 叠写层账").fetchall()]
    ns = [dict(r) for r in c.execute("SELECT * FROM 名空间册").fetchall()]
    busy = [
        dict(r)
        for r in c.execute("SELECT * FROM 忙点闸 WHERE 状态='占用'").fetchall()
    ]

    issues: list[str] = []
    by_mount = {m["挂载号"]: m for m in mounts}
    active_layers = [l for l in layers if l["状态"] == 层在用]
    layer_by_id = {l["层号"]: l for l in layers}

    for m in mounts:
        if m["状态"] != "已挂":
            continue
        if m["传播"] not in ("private", "shared", "slave"):
            issues.append(f"{m['挂载号']} 传播非法")
        if 规整策略(m["叠写策略"]) is None:
            issues.append(f"{m['挂载号']} 叠写策略非法")

    for l in active_layers:
        m = by_mount.get(l["挂载号"])
        if m is None:
            issues.append(f"层号 {l['层号']} 无对应挂载账")
            continue
        if m["状态"] != "已挂":
            issues.append(f"层号 {l['层号']} 仍在用但挂载 {l['挂载号']} 已卸")
        if (规整策略(m["叠写策略"]) or 默认策略) == 策略_硬拒:
            issues.append(f"层号 {l['层号']} 出现在硬拒只读挂载 {l['挂载号']}")
        if m["状态"] == "已挂" and not m["只读"]:
            issues.append(f"层号 {l['层号']} 存在但挂载 {l['挂载号']} 非只读")

    active_ids = {l["层号"] for l in active_layers}
    for a in attempts:
        wid = a["write_try_id"]
        m = by_mount.get(a["挂载号"])
        if m is None:
            issues.append(f"写尝试 {wid} 指向不存在的挂载")
            continue
        if a["结果"] == 结果_拒绝 and a["层号"]:
            issues.append(f"写尝试 {wid} 拒绝却带层号 {a['层号']}")
        if a["结果"] == 结果_成功 and not a["只读"] and a["层号"]:
            issues.append(f"写尝试 {wid} 可写成功不应带层号")
        if a["结果"] != 结果_成功 or not a["只读"]:
            continue
        ap = 规整策略(a["策略"]) or 默认策略
        if ap == 策略_硬拒:
            issues.append(f"写尝试 {wid} 在硬拒只读上成功")
            continue
        if not a["层号"]:
            issues.append(f"写尝试 {wid} 复制成功缺少层号")
            continue
        lay = layer_by_id.get(a["层号"])
        if lay is None:
            if m["状态"] == "已挂":
                issues.append(f"写尝试 {wid} 层号 {a['层号']} 不可查")
            continue
        if lay["挂载号"] != a["挂载号"]:
            issues.append(f"写尝试 {wid} 层号归属错挂载")
        if lay["状态"] != 层在用 and m["状态"] == "已挂":
            issues.append(f"写尝试 {wid} 层号已删但挂载仍在")

    for l in active_layers:
        if not any(
            a["结果"] == 结果_成功 and a["层号"] == l["层号"] for a in attempts
        ):
            issues.append(f"层号 {l['层号']} 无成功写尝试账")

    issues += 层凭证.审计(c)

    stats = {
        "名空间数": len(ns),
        "已挂数": len([m for m in mounts if m["状态"] == "已挂"]),
        "挂载记录数": len(mounts),
        "忙点数": len(busy),
        "写尝试数": len(attempts),
        "叠写层数": len(active_layers),
        "叠写层号": [l["层号"] for l in active_layers],
        "叠写凭证数": c.execute(
            "SELECT COUNT(*) n FROM 叠写层凭证表 WHERE 状态='在用'"
        ).fetchone()["n"],
        "硬拒挂载数": len(
            [
                m
                for m in mounts
                if m["状态"] == "已挂"
                and (规整策略(m["叠写策略"]) or 默认策略) == 策略_硬拒
            ]
        ),
        "复制挂载数": len(
            [
                m
                for m in mounts
                if m["状态"] == "已挂"
                and (规整策略(m["叠写策略"]) or 默认策略) == 策略_复制
            ]
        ),
    }
    
    for lid in stats["叠写层号"]:
        if lid not in active_ids:
            issues.append(f"层号 {lid} 台账不自洽")
    return issues, stats






建表 = """
CREATE TABLE IF NOT EXISTS 写尝试账 (
  write_try_id TEXT PRIMARY KEY,
  挂载号 TEXT NOT NULL,
  只读 INTEGER NOT NULL DEFAULT 0,
  策略 TEXT NOT NULL DEFAULT 'deny',
  结果 TEXT NOT NULL DEFAULT '拒绝',
  层号 TEXT NOT NULL DEFAULT '',
  内容 TEXT NOT NULL DEFAULT '',
  说明 TEXT NOT NULL DEFAULT '',
  只读版本 INTEGER NOT NULL DEFAULT 0,
  发起时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 叠写层账 (
  层号 TEXT PRIMARY KEY,
  挂载号 TEXT NOT NULL,
  内容 TEXT NOT NULL DEFAULT '',
  状态 TEXT NOT NULL DEFAULT '在用',
  建时 TEXT NOT NULL,
  删时 TEXT NOT NULL DEFAULT '',
  write_try_id TEXT NOT NULL DEFAULT ''
);
"""


def 补挂载列(c: sqlite3.Connection) -> None:
    cols = {r[1] for r in c.execute("PRAGMA table_info(挂载账)").fetchall()}
    if "叠写策略" not in cols:
        c.execute("ALTER TABLE 挂载账 ADD COLUMN 叠写策略 TEXT NOT NULL DEFAULT 'deny'")
    if "只读版本" not in cols:
        c.execute("ALTER TABLE 挂载账 ADD COLUMN 只读版本 INTEGER NOT NULL DEFAULT 0")
    if "基础内容" not in cols:
        c.execute(
            "ALTER TABLE 挂载账 ADD COLUMN 基础内容 TEXT NOT NULL DEFAULT '底层内容'"
        )


def _bf_gate_23(conn=None, 键: str = ""):
    from app.modules import 叠写层凭证 as _proof
    ok = _proof.叠写后再写放行(conn, 键)
    _ = _proof.登记证明(conn)
    return ok


def _bf_report_23(extra: dict | None = None) -> dict:
    from app.modules import 叠写层凭证 as _proof
    data = _proof.巡检包({"scope": "mountbay", "nn": "23"})
    if extra:
        data.update(extra)
    return data

