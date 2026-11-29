import React, { useEffect, useState } from "react";
import { get } from "../api.js";

export default function 载界验() {
  const [v, setV] = useState(null);
  const [err, setErr] = useState("");
  const load = () => get("/载界验").then(setV).catch((e) => setErr(String(e)));
  useEffect(() => {
    load();
  }, []);
  return (
    <div className="牌">
      <h2>载界验</h2>
      <p>核对名空间、挂载、忙点、写尝试与叠写层账是否同票。</p>
      <div className="行"><button onClick={load}>重新核对</button></div>
      {err && <p className="bad">{err}</p>}
      {v && (
        <>
          <p className={v.valid ? "ok" : "bad"}>{v.valid ? "通过" : "未过"} · {v.说明}</p>
          <div className="格网">
            <div className="格"><span className="静">名空间</span><b>{v.名空间数}</b></div>
            <div className="格"><span className="静">已挂</span><b>{v.已挂数}</b></div>
            <div className="格"><span className="静">忙点</span><b>{v.忙点数}</b></div>
            <div className="格"><span className="静">写尝试</span><b>{v.写尝试数}</b></div>
            <div className="格"><span className="静">在用叠写层</span><b>{v.叠写层数}</b></div>
          </div>
          <h3>在用叠写层号</h3>
          {v.叠写层号 && v.叠写层号.length ? (
            <table className="表">
              <thead><tr><th>层号</th></tr></thead>
              <tbody>
                {v.叠写层号.map((l) => (
                  <tr key={l}><td className="path">{l}</td></tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="静">（无在用层号）</p>
          )}
          {v.issues && v.issues.length > 0 && (
            <>
              <h3>问题</h3>
              <ul>
                {v.issues.map((x, i) => (
                  <li key={i} className="bad">{x}</li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </div>
  );
}
