import React, { useEffect, useState } from "react";
import { Sparkles, X } from "lucide-react";
import type { ScaleDimensionConfig, VariableMapping } from "../api/types";

interface Props {
  open: boolean;
  mappings: VariableMapping[];
  initial?: ScaleDimensionConfig | null;
  onClose: () => void;
  onSave: (dim: ScaleDimensionConfig) => void;
}

const isLikelyReverse = (m: VariableMapping): boolean => {
  const txt = `${m.original_name} ${m.label || ""}`.toLowerCase();
  return (
    txt.includes("反向") ||
    txt.includes("reverse") ||
    txt.includes("(-)") ||
    txt.includes("（r）") ||
    txt.includes("(r)")
  );
};

export const DimensionModal: React.FC<Props> = ({
  open,
  mappings,
  initial,
  onClose,
  onSave,
}) => {
  const [label, setLabel] = useState("");
  const [name, setName] = useState("");
  const [minVal, setMinVal] = useState(1);
  const [maxVal, setMaxVal] = useState(5);
  const [agg, setAgg] = useState<"mean" | "sum">("mean");
  const [items, setItems] = useState<string[]>([]);
  const [revItems, setRevItems] = useState<string[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    if (open) {
      setLabel(initial?.label || "");
      setName(initial?.name || "");
      setMinVal(initial?.min_val ?? 1);
      setMaxVal(initial?.max_val ?? 5);
      setAgg(initial?.aggregation ?? "mean");
      setItems(initial?.items ?? []);
      setRevItems(initial?.reverse_items ?? []);
      setError("");
    }
  }, [open, initial]);

  if (!open) return null;

  const selectedItemMappings = mappings.filter((m) => items.includes(m.spss_name));
  const suspectedRevInSelected = selectedItemMappings.filter(isLikelyReverse).map((m) => m.spss_name);

  const toggleItem = (col: string) => {
    if (items.includes(col)) {
      setItems(items.filter((x) => x !== col));
      setRevItems(revItems.filter((x) => x !== col));
    } else {
      setItems([...items, col]);
    }
  };

  const toggleRev = (col: string) => {
    setRevItems((prev) =>
      prev.includes(col) ? prev.filter((x) => x !== col) : [...prev, col]
    );
  };

  const handleAutoMarkReverse = () => {
    const merged = Array.from(new Set([...revItems, ...suspectedRevInSelected]));
    setRevItems(merged);
  };

  const handleSubmit = () => {
    const cleanName = name.trim();
    if (!/^[A-Za-z][A-Za-z0-9_]{0,31}$/.test(cleanName)) {
      setError("英文变量名必须以字母开头，仅含字母/数字/下划线（不超过 32 字符）");
      return;
    }
    if (items.length === 0) {
      setError("请至少勾选 1 道属于该维度的题项");
      return;
    }
    onSave({
      name: cleanName,
      label: label.trim() || cleanName,
      items,
      reverse_items: revItems.filter((r) => items.includes(r)),
      min_val: Number(minVal),
      max_val: Number(maxVal),
      aggregation: agg,
    });
    onClose();
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" style={{ width: 740 }} onClick={(e) => e.stopPropagation()}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
          <h3 style={{ margin: 0 }}>{initial ? "编辑量表维度" : "新建量表维度与反向计分题"}</h3>
          <button className="btn" onClick={onClose}><X size={15} /></button>
        </div>

        <div className="grid-2" style={{ marginBottom: 10 }}>
          <div>
            <label className="field-label">维度中文名称</label>
            <input className="input" value={label} placeholder="例如：学习动机" onChange={(e) => setLabel(e.target.value)} />
          </div>
          <div>
            <label className="field-label">维度英文变量名</label>
            <input className="input" value={name} placeholder="例如：Motivation" onChange={(e) => setName(e.target.value)} />
          </div>
        </div>

        <div className="grid-3" style={{ marginBottom: 12 }}>
          <div>
            <label className="field-label">量表最小值</label>
            <input className="input" type="number" value={minVal} onChange={(e) => setMinVal(Number(e.target.value))} />
          </div>
          <div>
            <label className="field-label">量表最大值</label>
            <input className="input" type="number" value={maxVal} onChange={(e) => setMaxVal(Number(e.target.value))} />
          </div>
          <div>
            <label className="field-label">维度合成方式</label>
            <select className="select" value={agg} onChange={(e) => setAgg(e.target.value as "mean" | "sum")}>
              <option value="mean">维度均分 (推荐)</option>
              <option value="sum">维度总分</option>
            </select>
          </div>
        </div>

        <div className="grid-2">
          <div>
            <label className="field-label">① 勾选所属题项</label>
            <div className="checklist" style={{ maxHeight: 220 }}>
              {mappings.map((m) => (
                <label className="check-item" key={m.spss_name}>
                  <input type="checkbox" checked={items.includes(m.spss_name)} onChange={() => toggleItem(m.spss_name)} />
                  <span>
                    <strong>{m.spss_name}</strong> · {m.original_name}
                    {isLikelyReverse(m) && (
                      <span style={{ marginLeft: 6, fontSize: 11, color: "#d97706", fontWeight: 600 }}>[疑似反向]</span>
                    )}
                  </span>
                </label>
              ))}
            </div>
          </div>

          <div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 5 }}>
              <label className="field-label" style={{ marginBottom: 0 }}>② 勾选其中反向计分题</label>
              {suspectedRevInSelected.length > 0 && (
                <button
                  className="btn"
                  style={{ padding: "2px 8px", fontSize: 11.5 }}
                  onClick={handleAutoMarkReverse}
                >
                  <Sparkles size={12} /> 一键勾选疑似反向题
                </button>
              )}
            </div>
            <div className="checklist" style={{ maxHeight: 220 }}>
              {selectedItemMappings.length === 0 ? (
                <div style={{ color: "var(--muted)", fontSize: 12.5, padding: 12 }}>
                  请先在左侧 ① 勾选属于该维度的题项，右侧将仅显示已选题项供确认反向计分。
                </div>
              ) : (
                selectedItemMappings.map((m) => (
                  <label
                    className="check-item"
                    key={m.spss_name}
                    style={
                      isLikelyReverse(m)
                        ? { background: "#fffbeb", borderRadius: 6, padding: "4px 6px" }
                        : undefined
                    }
                  >
                    <input type="checkbox" checked={revItems.includes(m.spss_name)} onChange={() => toggleRev(m.spss_name)} />
                    <span>
                      <strong>{m.spss_name}</strong> · {m.original_name}
                    </span>
                  </label>
                ))
              )}
            </div>
          </div>
        </div>

        {error && <p style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 10 }}>{error}</p>}

        <div style={{ display: "flex", justifyContent: "flex-end", gap: 10, marginTop: 16 }}>
          <button className="btn" onClick={onClose}>取消</button>
          <button className="btn btn-primary" onClick={handleSubmit}>保存维度</button>
        </div>
      </div>
    </div>
  );
};
