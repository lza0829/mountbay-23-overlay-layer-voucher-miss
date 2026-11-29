import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

const 策略名 = { deny: "硬拒", cow: "复制" };

export default function 挂载账() {
  const [rows, setRows] = useState([]);
  const [ns, setNs] = useState([]);
  const [err, setErr] = useState("");
  const [只读, set只读] = useState(true);
  const [叠写策略, set叠写策略] = useState("deny");
  const load = async () => {
    setNs(await get("/名空间册"));
    setRows(await get("/挂载账"));
  };
  useEffect(() => {
    load().catch((e) => setErr(String(e)));
  }, []);
  async function 申请() {
    try {
      let list = ns;
      if (!list.length) {
        const n = await post("/演示/入册", { 别名: "自动名空间" });
        list = [n];
        setNs(list);
      }
      await post("/演示/申请挂载", {
        名空间键: list[0].名空间键,
        源路径: "/var/demo",
        目标路径: "/mnt/demo",
        传播: "private",
        只读,
        叠写策略,
      });
      await load();
    } catch (e) {
      setErr(String(e));
    }
  }
  return (
    <div className="牌">
      <h2>挂载账</h2>
      <p>
        源路径绑定到目标路径；只读列与叠写层号列同屏可见。硬拒挂载的层号列渲染为空串。
      </p>
      <div className="行">
        <label className="静">
          <input type="checkbox" checked={只读} onChange={(e) => set只读(e.target.checked)} /> 只读挂载
        </label>
        <select value={叠写策略} onChange={(e) => set叠写策略(e.target.value)}>
          <option value="deny">硬拒只读</option>
          <option value="cow">写时复制</option>
        </select>
        <button className="主钮" onClick={申请}>申请演示挂载</button>
      </div>
      {err && <p className="bad">{err}</p>}
      <table className="表">
        <thead>
          <tr>
            <th>挂载号</th>
            <th>名空间</th>
            <th>源</th>
            <th>目标</th>
            <th>传播</th>
            <th>只读</th>
            <th>叠写策略</th>
            <th>层号</th>
            <th>状态</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.挂载号}>
              <td className="path">{r.挂载号}</td>
              <td className="path">{r.名空间键}</td>
              <td className="path">{r.源路径}</td>
              <td className="path">{r.目标路径}</td>
              <td>{r.传播}</td>
              <td>
                <span className={r.readonly ? "徽标 只读" : "徽标 可写"}>
                  {r.readonly ? "只读" : "可写"}
                </span>
              </td>
              <td>{策略名[r.叠写策略] || r.叠写策略}</td>
              <td className="path">{r.layer_id || ""}</td>
              <td>{r.状态}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
