import React, { useEffect, useState } from "react";
import { Sparkles, X } from "lucide-react";
import type { ScaleDimensionConfig, VariableMapping } from "../api/types";
import { GlassButton } from "@/components/liquid-glass/glass-button";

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
    <div className="lg-modal-backdrop" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={initial ? "编辑量表维度" : "新建量表维度与反向计分题"}
        className="lg-modal-sheet !w-[760px]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="lg-modal-scroll">
        <div className="mb-3.5 flex items-center justify-between gap-3">
          <h3 className="m-0 text-[16px] font-bold">
            {initial ? "编辑量表维度" : "新建量表维度与反向计分题"}
          </h3>
          <GlassButton
            size="sm"
            material="clear"
            aria-label="关闭弹窗"
            icon={<X />}
            className="w-8 !px-0"
            onClick={onClose}
          />
        </div>

        <div className="mb-3 grid grid-cols-1 gap-3 md:grid-cols-2">
          <div>
            <label className="field-label">维度中文名称</label>
            <input className="lg-input" value={label} placeholder="例如：学习动机" onChange={(e) => setLabel(e.target.value)} />
          </div>
          <div>
            <label className="field-label">维度英文变量名</label>
            <input className="lg-input" value={name} placeholder="例如：Motivation" onChange={(e) => setName(e.target.value)} />
          </div>
        </div>

        <div className="mb-3.5 grid grid-cols-1 gap-3 md:grid-cols-3">
          <div>
            <label className="field-label">量表最小值</label>
            <input className="lg-input" type="number" value={minVal} onChange={(e) => setMinVal(Number(e.target.value))} />
          </div>
          <div>
            <label className="field-label">量表最大值</label>
            <input className="lg-input" type="number" value={maxVal} onChange={(e) => setMaxVal(Number(e.target.value))} />
          </div>
          <div>
            <label className="field-label">维度合成方式</label>
            <select className="lg-select" value={agg} onChange={(e) => setAgg(e.target.value as "mean" | "sum")}>
              <option value="mean">维度均分 (推荐)</option>
              <option value="sum">维度总分</option>
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
          <div>
            <label className="field-label">① 勾选所属题项</label>
            <div className="lg-checklist max-h-[220px]">
              {mappings.map((m) => (
                <label className="lg-check-item" key={m.spss_name}>
                  <input type="checkbox" checked={items.includes(m.spss_name)} onChange={() => toggleItem(m.spss_name)} />
                  <span>
                    <strong>{m.spss_name}</strong> · {m.original_name}
                    {isLikelyReverse(m) && (
                      <span className="ml-1.5 text-[11px] font-semibold text-[var(--warning)]">[疑似反向]</span>
                    )}
                  </span>
                </label>
              ))}
            </div>
          </div>

          <div>
            <div className="mb-1.5 flex items-center justify-between gap-2">
              <label className="field-label !mb-0">② 勾选其中反向计分题</label>
              {suspectedRevInSelected.length > 0 && (
                <GlassButton
                  size="sm"
                  material="tinted"
                  className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                  icon={<Sparkles />}
                  iconPosition="start"
                  onClick={handleAutoMarkReverse}
                >
                  一键勾选疑似反向题
                </GlassButton>
              )}
            </div>
            <div className="lg-checklist max-h-[220px]">
              {selectedItemMappings.length === 0 ? (
                <div className="p-3 text-[12.5px] text-[var(--muted-foreground)]">
                  请先在左侧 ① 勾选属于该维度的题项，右侧将仅显示已选题项供确认反向计分。
                </div>
              ) : (
                selectedItemMappings.map((m) => (
                  <label
                    className={`lg-check-item ${
                      isLikelyReverse(m) ? "rounded-md bg-[var(--warning-bg)] !px-1.5" : ""
                    }`}
                    key={m.spss_name}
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

        {error && <p className="mt-2.5 text-[12.5px] text-[var(--danger)]">{error}</p>}

        <div className="mt-4 flex justify-end gap-3">
          <GlassButton
            size="sm"
            material="tinted"
            className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
            onClick={onClose}
          >
            取消
          </GlassButton>
          <GlassButton
            size="sm"
            material="tinted"
            className="bg-[#0a6cff] text-white"
            onClick={handleSubmit}
          >
            保存维度
          </GlassButton>
        </div>
        </div>
      </div>
    </div>
  );
};
