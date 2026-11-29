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

## 23 叠写层凭证

同路径叠写：首次写成功同票落层凭证（挂载号、层号、路径摘要、凭证时刻）；
此后同路径再写必须先核到层凭证。拍板 **同票层凭证臂**：再写与凭证同笔，
抠凭证后再写整拒（错码 `叠写凭证空`，HTTP 409），层号集合不得变大；
唯一层灯在无凭证时不得亮绿（与层号集合分开盯）。

- 路径摘要 = 首次写折叠值（`p-` 前缀），凭证号前缀 `ovv-`；再写同票消化凭证。
- 硬约束：正文与凭证补登抢锁失败闭（409）；邻挂凭证禁开层（凭证按挂载号+路径摘要收口）；
  半截凭证撤回（凭证已写层未提交同笔回滚）；卸挂清层带走凭证层号（`撤回凭证`/`凭证层号` 同票回传）。
- 在用层不唯一即判废态，写闸禁双写；第二层号而凭证仍指第一层判废。
- 只读核证 `GET /核证/叠写凭证` 交回挂载号、层号、路径摘要、凭证有无、唯一层灯、核对位；
  `POST /核证/叠写凭证/巡检` 为有层无票的挂载补登凭证（只钉已有层，禁开层）。
- 叠写检 `GET /mnt/{id}/overlay` 同屏回传凭证有无、唯一层灯、路径摘要、核对位；
  载界验并入凭证总核，回传 `叠写凭证数`。
- 前端 `叠写凭证核证` 页亮层号/路径摘要/凭证态/唯一层灯，页格计层集合（不看徽标色）；
  侧栏标注错码 `叠写凭证空`。

接口：

```
GET  /核证/叠写凭证[?键=]
POST /核证/叠写凭证/巡检   {挂载号?}
```

夹具与测试：

```bash
cd backend
pytest tests            # test_overlay_voucher_same.py / test_overlay_voucher_gap.py
```

夹具分叠在 `fixtures/23-overlay-layer-voucher/`（`层凭证同票叠.json` / `开层缺口叠.json`），
夹具锁为 `fixtures/23-overlay-layer-voucher/layer-voucher`。
