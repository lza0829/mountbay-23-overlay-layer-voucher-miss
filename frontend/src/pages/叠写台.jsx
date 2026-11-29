import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

const 策略名 = { deny: "硬拒", cow: "复制" };

export default function 叠写台() {
  const [rows, setRows] = useState([]);
  const [tries, setTries] = useState([]);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const load = async () => {
    setRows(await get("/挂载账"));
    setTries(await get("/写尝试账"));
  };
  useEffect(() => {
    load().catch((e) => setMsg(String(e)));
  }, []);

  async function 发起写(挂载号, 内容) {
    setBusy(true);
    try {
      const r = await post(`/mnt/${挂载号}/write-try`, { 内容 });
      setMsg(
        `写尝试 ${r.write_try_id} ${r.try_ok ? "成功" : "失败"} · 结果=${r.结果}` +
          (r.layer_id ? ` · 层号=${r.layer_id}` : "")
      );
    } catch (e) {
      setMsg("写被拒：" + String(e));
    }
    await load();
    setBusy(false);
  }

  async function 改只读(挂载号, 只读) {
    setBusy(true);
    try {
      await post(`/mnt/${挂载号}/readonly`, { 只读 });
      setMsg("只读标志已改");
    } catch (e) {
      setMsg("改只读被拒（并发失败闭）：" + String(e));
    }
    await load();
    setBusy(false);
  }

  async function 检(挂载号) {
    try {
      const p = await get(`/mnt/${挂载号}/overlay`);
      setMsg(
        `叠写检：readonly=${p.readonly} · try_ok=${p.try_ok} · ` +
          `layer_id=${p.layer_id === "" ? "（空串）" : p.layer_id} · valid=${p.valid}`
      );
    } catch (e) {
      setMsg(String(e));
    }
  }

  async function 卸(挂载号) {
    try {
      const r = await post(`/mnt/${挂载号}/umount`);
      setMsg(`已卸载，同票删层：${(r.删除层号 || []).join(", ") || "（无）"}`);
    } catch (e) {
      setMsg("卸载被拒：" + String(e));
    }
    await load();
  }

  return (
    <div>
      <div className="牌">
        <h2>叠写台</h2>
        <p>
          只读挂上发起写：硬拒则写稳定失败且无层号；复制则写成功并产生 ovl- 层号，读走上层，卸载时层与挂同票删。
        </p>
        {msg && <p className="静">{msg}</p>}
        <table className="表">
          <thead>
            <tr>
              <th>挂载号</th>
              <th>目标</th>
              <th>只读徽标</th>
              <th>叠写策略</th>
              <th>层号</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.挂载号}>
                <td className="path">{r.挂载号}</td>
                <td className="path">{r.目标路径}</td>
                <td>
                  <span className={r.readonly ? "徽标 只读" : "徽标 可写"}>
                    {r.readonly ? "只读" : "可写"}
                  </span>
                </td>
                <td>{策略名[r.叠写策略] || r.叠写策略}</td>
                <td className="path">{r.layer_id || ""}</td>
                <td className="行">
                  <button disabled={busy || r.状态 !== "已挂"} onClick={() => 发起写(r.挂载号, "页面写入")}>
                    发起写
                  </button>
                  <button disabled={busy || r.状态 !== "已挂"} onClick={() => 检(r.挂载号)}>
                    叠写检
                  </button>
                  {r.readonly ? (
                    <button disabled={busy || r.状态 !== "已挂"} onClick={() => 改只读(r.挂载号, false)}>
                      改可写
                    </button>
                  ) : (
                    <button disabled={busy || r.状态 !== "已挂"} onClick={() => 改只读(r.挂载号, true)}>
                      改只读
                    </button>
                  )}
                  <button disabled={busy || r.状态 !== "已挂"} onClick={() => 卸(r.挂载号)}>
                    卸载
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="牌">
        <h2>写尝试账</h2>
        <p>每次写尝试都入账：成功或拒绝均留痕（wt- 前缀），拒绝体不带层号。</p>
        <table className="表">
          <thead>
            <tr>
              <th>write_try_id</th>
              <th>挂载号</th>
              <th>只读</th>
              <th>策略</th>
              <th>结果</th>
              <th>层号</th>
              <th>发起时</th>
            </tr>
          </thead>
          <tbody>
            {tries.map((t) => (
              <tr key={t.write_try_id}>
                <td className="path">{t.write_try_id}</td>
                <td className="path">{t.挂载号}</td>
                <td>{t.readonly ? "只读" : "可写"}</td>
                <td>{策略名[t.策略] || t.策略}</td>
                <td className={t.try_ok ? "ok" : "bad"}>{t.结果}</td>
                <td className="path">{t.layer_id || ""}</td>
                <td className="静">{t.发起时}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
