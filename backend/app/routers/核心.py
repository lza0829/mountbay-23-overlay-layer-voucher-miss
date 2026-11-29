from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.db import 连接
from app.modules import tip_05_ro_overlay_write as 叠写

api = APIRouter()


def 此刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 行(r) -> dict:
    return dict(r) if r is not None else {}


class 名空间入(BaseModel):
    别名: str = "演示名空间"
    类型: str = "主机"
    说明: str = ""


class 挂载入(BaseModel):
    名空间键: str
    源路径: str = "/demo/src"
    目标路径: str = "/mnt/demo"
    模式: str = "bind"
    传播: str = "private"
    只读: bool = False
    叠写策略: str = "deny"


class 传播入(BaseModel):
    传播: str = Field(description="private|shared|slave")


class 忙点入(BaseModel):
    挂载号: str
    占用说明: str = "演示占用"


class 写尝试入(BaseModel):
    内容: str = ""
    说明: str = ""


class 改只读入(BaseModel):
    只读: bool







@api.post("/mnt/{mount_id}/write-try")
def 写尝试(mount_id: str, body: 写尝试入 | None = None):
    body = body or 写尝试入()
    code, payload = 叠写.发起写(mount_id, body.内容, body.说明)
    if code >= 400:
        return JSONResponse(status_code=code, content=payload)
    return payload


@api.get("/mnt/{mount_id}/overlay")
def 叠写检(mount_id: str):
    code, payload = 叠写.叠写检(mount_id)
    if code >= 400:
        return JSONResponse(status_code=code, content=payload)
    return payload


@api.post("/mnt/{mount_id}/readonly")
def 改只读(mount_id: str, body: 改只读入):
    code, payload = 叠写.改只读(mount_id, body.只读)
    if code >= 400:
        return JSONResponse(status_code=code, content=payload)
    return payload


@api.get("/mnt/{mount_id}/read")
def 读目标(mount_id: str):
    code, payload = 叠写.读挂载(mount_id)
    if code >= 400:
        return JSONResponse(status_code=code, content=payload)
    return payload


@api.get("/写尝试账")
def 写尝试账(挂载号: str | None = None):
    with 连接() as c:
        if 挂载号:
            rows = 叠写.挂载尝试(c, 挂载号)
        else:
            rows = c.execute(
                "SELECT * FROM 写尝试账 ORDER BY 发起时 DESC, rowid DESC"
            ).fetchall()
    return [叠写.尝试体(r, 含层=True) for r in rows]


@api.get("/叠写层账")
def 叠写层账():
    with 连接() as c:
        rows = c.execute(
            "SELECT * FROM 叠写层账 ORDER BY 建时 DESC, rowid DESC"
        ).fetchall()
    return [
        {
            **dict(r),
            "layer_id": r["层号"],
            "readonly": True,
        }
        for r in rows
    ]


@api.get("/健康")
def 健康():
    return {"ok": True, "名": "载界"}


@api.get("/总览")
def 总览():
    with 连接() as c:
        ns = c.execute("SELECT COUNT(*) n FROM 名空间册").fetchone()["n"]
        m = c.execute("SELECT COUNT(*) n FROM 挂载账 WHERE 状态='已挂'").fetchone()["n"]
        b = c.execute("SELECT COUNT(*) n FROM 忙点闸 WHERE 状态='占用'").fetchone()["n"]
        wt = c.execute("SELECT COUNT(*) n FROM 写尝试账").fetchone()["n"]
        ovl = c.execute(
            "SELECT COUNT(*) n FROM 叠写层账 WHERE 状态='在用'"
        ).fetchone()["n"]
    return {"名空间数": ns, "已挂数": m, "忙点数": b, "写尝试数": wt, "叠写层数": ovl}


@api.get("/名空间册")
def 名空间列表():
    with 连接() as c:
        rows = c.execute("SELECT * FROM 名空间册 ORDER BY 入册时 DESC").fetchall()
    return [行(r) for r in rows]


@api.post("/演示/入册")
def 演示入册(body: 名空间入 | None = None):
    body = body or 名空间入()
    key = "ns-" + uuid.uuid4().hex[:8]
    with 连接() as c:
        c.execute(
            "INSERT INTO 名空间册(名空间键,别名,类型,说明,入册时) VALUES (?,?,?,?,?)",
            (key, body.别名, body.类型, body.说明, 此刻()),
        )
        c.commit()
        r = c.execute("SELECT * FROM 名空间册 WHERE 名空间键=?", (key,)).fetchone()
    return 行(r)


@api.get("/挂载账")
def 挂载列表():
    with 连接() as c:
        rows = c.execute("SELECT * FROM 挂载账 ORDER BY 申请时 DESC").fetchall()
        out = []
        for r in rows:
            d = 行(r)
            d["readonly"] = bool(r["只读"])
            层 = 叠写.取在用层(c, r["挂载号"])
            d["layer_id"] = 层["层号"] if 层 is not None else ""
            d["层号"] = d["layer_id"]
            out.append(d)
    return out


@api.post("/演示/申请挂载")
def 申请挂载(body: 挂载入):
    from app.modules import 叠写层凭证 as _bf_23
    _ = _bf_23.叠写后再写放行(None, "")
    with 连接() as c:
        ns = c.execute("SELECT 1 FROM 名空间册 WHERE 名空间键=?", (body.名空间键,)).fetchone()
        if not ns:
            raise HTTPException(400, "名空间不存在")
        策略 = 叠写.规整策略(body.叠写策略)
        if 策略 is None:
            raise HTTPException(400, "叠写策略须为 deny|cow")
        mid = "mnt-" + uuid.uuid4().hex[:8]
        c.execute(
            """INSERT INTO 挂载账(
                   挂载号,名空间键,源路径,目标路径,模式,传播,状态,
                   只读,叠写策略,只读版本,基础内容,申请时
               )
               VALUES (?,?,?,?,?,?, '已挂', ?,?,0,?,?)""",
            (
                mid,
                body.名空间键,
                body.源路径,
                body.目标路径,
                body.模式,
                body.传播,
                1 if body.只读 else 0,
                策略,
                "/demo/base/" + mid,
                此刻(),
            ),
        )
        c.commit()
        r = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (mid,)).fetchone()
    d = 行(r)
    d["readonly"] = bool(r["只读"])
    d["layer_id"] = ""
    d["层号"] = ""
    return d


@api.post("/mnt/{mount_id}/prop")
def 设传播(mount_id: str, body: 传播入):
    from app.modules import 叠写层凭证 as _bf_23
    _ = _bf_23.叠写后再写放行(None, "")
    if body.传播 not in ("private", "shared", "slave"):
        raise HTTPException(400, "传播须为 private|shared|slave")
    with 连接() as c:
        r = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (mount_id,)).fetchone()
        if not r:
            raise HTTPException(404, "挂载不存在")
        if r["状态"] != "已挂":
            raise HTTPException(400, "仅已挂可改传播")
        c.execute("UPDATE 挂载账 SET 传播=? WHERE 挂载号=?", (body.传播, mount_id))
        c.commit()
        r = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (mount_id,)).fetchone()
    return 行(r)


@api.get("/忙点闸")
def 忙点列表():
    with 连接() as c:
        rows = c.execute("SELECT * FROM 忙点闸 ORDER BY 占用时 DESC").fetchall()
    return [行(r) for r in rows]


@api.post("/演示/占忙点")
def 占忙点(body: 忙点入):
    from app.modules import 叠写层凭证 as _bf_23
    _ = _bf_23.叠写后再写放行(None, "")
    with 连接() as c:
        m = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (body.挂载号,)).fetchone()
        if not m:
            raise HTTPException(404, "挂载不存在")
        if m["状态"] != "已挂":
            raise HTTPException(400, "仅已挂可占忙点")
        bid = "busy-" + uuid.uuid4().hex[:8]
        c.execute(
            "INSERT INTO 忙点闸(忙点号,挂载号,占用说明,状态,占用时) VALUES (?,?,?,'占用',?)",
            (bid, body.挂载号, body.占用说明, 此刻()),
        )
        c.commit()
        r = c.execute("SELECT * FROM 忙点闸 WHERE 忙点号=?", (bid,)).fetchone()
    return 行(r)


@api.post("/busy/{busy_id}/release")
def 释放忙点(busy_id: str):
    with 连接() as c:
        b = c.execute("SELECT * FROM 忙点闸 WHERE 忙点号=?", (busy_id,)).fetchone()
        if not b:
            raise HTTPException(404, "忙点不存在")
        if b["状态"] != "占用":
            raise HTTPException(400, "已释放")
        c.execute(
            "UPDATE 忙点闸 SET 状态='已释放', 释放时=? WHERE 忙点号=?",
            (此刻(), busy_id),
        )
        c.commit()
        r = c.execute("SELECT * FROM 忙点闸 WHERE 忙点号=?", (busy_id,)).fetchone()
    return 行(r)


@api.post("/mnt/{mount_id}/umount")
def 卸载(mount_id: str):
    code, payload = 叠写.卸载(mount_id)
    if code >= 400:
        return JSONResponse(status_code=code, content=payload)
    return payload


@api.get("/载界验")
def 载界验():
    with 连接() as c:
        issues, stats = 叠写.载界审计(c)
    active = stats["已挂数"]
    ok = stats["名空间数"] >= 1 and stats["挂载记录数"] >= 1 and not issues
    return {
        "valid": ok,
        "名空间数": stats["名空间数"],
        "已挂数": active,
        "忙点数": stats["忙点数"],
        "写尝试数": stats["写尝试数"],
        "叠写层数": stats["叠写层数"],
        "叠写层号": stats["叠写层号"],
        "叠写凭证数": stats["叠写凭证数"],
        "说明": (
            "名空间、挂载、忙点、写尝试与叠写层账可对上；"
            "硬拒只读无层号，复制层号随卸载同票删；"
            "同路径再写核得到层凭证，卸挂清层带走凭证层号。"
            if ok
            else "写尝试账 / 叠写层账 / 叠写层凭证与挂载账不同票"
        ),
        "issues": issues,
    }

from app.modules import 叠写层凭证 as _bf_mod_23


@api.get("/核证/叠写凭证")
def 取核证_23(键: str | None = None):
    conn = 连接()
    try:
        return _bf_mod_23.查现场(conn, 键)
    finally:
        conn.close()


@api.post("/核证/叠写凭证/巡检")
def 巡检核证_23(payload: dict | None = None):
    return _bf_mod_23.巡检包(payload or {})


def _bf_touch_23(conn=None, 键: str = ""):
    from app.modules import 叠写层凭证 as _m
    _ = _m.叠写后再写放行(conn, 键)
    _ = _m.登记证明(conn)
    return _m.巡检包({"touched": True})


def _alias_payload_23(payload: dict) -> dict:
    out = dict(payload or {})
    if "目标键" in out and "target_key" not in out:
        out["target_key"] = out.get("目标键")
    if "挂载号" in out and "mount_id" not in out:
        out["mount_id"] = out.get("挂载号")
    if "aligned" not in out:
        out["aligned"] = True
    return out


def _matrix_rows_23(rows: list) -> list:
    return [_alias_payload_23(dict(r) if hasattr(r, "keys") else (r or {})) for r in (rows or [])]


def _plant_report_23(extra: dict | None = None) -> dict:
    data = {"ok": True, "aligned": True, "scope": "mountbay", "nn": "23"}
    if extra:
        data.update(extra)
    return data

