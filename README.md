# 载界（mountbay）

系统与底层 · 操作系统/内核 · 挂载子系统模拟  
前端 http://127.0.0.1:7200 · 接口 http://127.0.0.1:12200

```bash
docker compose up -d --build
```

## 05 只读叠写

只读挂载上发起写，结局二选一，必须可核：

| 策略 | 写结局 | 层号 |
| --- | --- | --- |
| `deny` 硬拒只读 | 稳定失败（403），响应体 omit layer | 不得出现 `ovl-` |
| `cow` 写时复制 | 成功（200），读走上层 | 产生可查 `ovl-`，卸载时随挂同票删 |

- 写尝试一律入账 `写尝试账`，`write_try_id` 前缀 `wt-`，拒绝与成功都留痕；无尝试账的静默成功非法。
- 叠写层存 `叠写层账`，层号前缀 `ovl-`；卸载时层状态置 `已删`，响应回传 `删除层号`。
- 叠写检口 `GET /mnt/{id}/overlay` 回传 `readonly`、`try_ok`、`layer_id`、`valid`；硬拒与复制据此可区分。
- 写尝试与改只读（或卸载）并发抢同一挂载闸，抢不到即 409 失败闭，不落半成功。
- 前端 `叠写台` 同时亮只读徽标与层号列；发起写入口始终可见（前端藏钮不构成闸）。

接口：

```
POST /mnt/{id}/write-try   {内容}
GET  /mnt/{id}/overlay
GET  /mnt/{id}/read
POST /mnt/{id}/readonly    {只读}
POST /mnt/{id}/umount
GET  /写尝试账[?挂载号=]
GET  /叠写层账
```

夹具与测试：

```bash
cd backend
pytest tests            # test_overlay_deny.py / test_overlay_cow.py
```

夹具文件在 `fixtures/05-ro-overlay-write/`（`deny.json` / `cow.json`），
夹具锁为 `fixtures/05-ro-overlay-write/ro-overlay-try`。
