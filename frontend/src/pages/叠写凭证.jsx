import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

export default function 页叠写凭证() {
  const [v, setV] = useState(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const load = () =>
    get("/核证/叠写凭证").then(setV).catch((e) => setErr(String(e.message || e)));
  useEffect(() => {
    load();
  }, []);

  async function 巡检() {
    setMsg("巡检补登中…");
    try {
      const r = await post("/核证/叠写凭证/巡检", {});
      const 败 = (r.补登 || []).filter((x) => x.态 === "失败闭").length;
      setMsg(
        `巡检完成：补登 ${(r.补登 || []).filter((x) => x.态 === "已补登").length} 笔` +
          (败 ? ` · ${败} 笔抢锁失败闭` : "")
      );
      await load();
    } catch (e) {
      setMsg(String(e));
    }
  }

  const rows = (v && v.rows) || [];
  const 层集合 = (v && v.层集合) || [];
  const 绿灯 = rows.filter((r) => r.唯一层灯 === "绿").length;

  return (
    <div>
      <div className="牌">
        <h2>叠写凭证核证</h2>
        <p>
          同票层凭证臂：首次叠写成功同票落下挂载号、层号、路径摘要、凭证时刻；
          同路径再写须先核到层凭证，抠凭证后再写整拒（错码 叠写凭证空），层号集合不得变大。
        </p>
        <div className="行">
          <button onClick={load}>刷新</button>
          <button className="次" onClick={巡检}>巡检补登</button>
        </div>
        {msg && <p className="静">{msg}</p>}
        {err && <p className="bad">{err}</p>}
        {v && (
          <div className="格网">
            <div className="格"><span className="静">层集合</span><b>{层集合.length}</b></div>
            <div className="格"><span className="静">在用凭证</span><b>{v.叠写凭证数}</b></div>
            <div className="格"><span className="静">唯一层灯绿</span><b>{绿灯}</b></div>
            <div className="格"><span className="静">灯灭</span><b>{rows.length - 绿灯}</b></div>
          </div>
        )}
        {v && (
          <p className={v.valid ? "ok" : "bad"}>
            {v.valid ? "凭证与层同票" : "凭证与层脱票"} · 臂={v.arm}
          </p>
        )}
      </div>

      <div className="牌">
        <h2>核证行</h2>
        <p>只读核证：挂载号、层号、路径摘要、凭证有无、唯一层灯、核对位，同屏可核。</p>
        <table className="表">
          <thead>
            <tr>
              <th>挂载号</th>
              <th>层号</th>
              <th>路径摘要</th>
              <th>凭证态</th>
              <th>唯一层灯</th>
              <th>核对位</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.挂载号}>
                <td className="path">{r.挂载号}</td>
                <td className="path">{r.层号 || ""}</td>
                <td className="path">{r.路径摘要 || ""}</td>
                <td>{r.凭证态}{r.凭证有无 ? ` · ${r.凭证号}` : ""}</td>
                <td className={r.唯一层灯 === "绿" ? "ok" : "bad"}>{r.唯一层灯}</td>
                <td className={r.核对位 ? "ok" : "bad"}>{r.核对位 ? "齐" : "判废"}</td>
              </tr>
            ))}
            {!rows.length && (
              <tr><td className="静" colSpan="6">（尚无叠写层与层凭证）</td></tr>
            )}
          </tbody>
        </table>
        {v && v.层集合 && v.层集合.length > 0 && (
          <>
            <h3>在用层集合</h3>
            <table className="表">
              <thead><tr><th>层号</th></tr></thead>
              <tbody>
                {v.层集合.map((l) => (
                  <tr key={l}><td className="path">{l}</td></tr>
                ))}
              </tbody>
            </table>
          </>
        )}
        {v && v.issues && v.issues.length > 0 && (
          <>
            <h3>问题</h3>
            <ul>
              {v.issues.map((x, i) => (
                <li key={i} className="bad">{x}</li>
              ))}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}
