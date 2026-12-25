import React, { useRef, useState } from "react";
import { ChevronDown, ChevronRight, Edit2, FileSpreadsheet, Plus, RefreshCw, Sparkles, Trash2, Upload } from "lucide-react";
import { apiClient } from "../api/client";
import type { ScaleDimensionConfig, SessionStateSnapshot, VariableMapping } from "../api/types";
import { DimensionModal } from "../components/DimensionModal";
import { GlassActionButton } from "@/components/liquid-glass/glass-action-button";
import { GlassButton } from "@/components/liquid-glass/glass-button";
import {
  GlassDialog,
  GlassDialogClose,
  GlassDialogContent,
  GlassDialogDescription,
  GlassDialogFooter,
  GlassDialogTitle,
} from "@/components/liquid-glass/glass-dialog";
import { GlassInput } from "@/components/liquid-glass/glass-input";

interface Props {
  state: SessionStateSnapshot;
  onStateChange: (next: SessionStateSnapshot) => void;
  notify: (msg: string, isErr?: boolean) => void;
}

const formatValLabelsSummary = (vl: Record<string, string>) => {
  const entries = Object.entries(vl || {});
  if (entries.length === 0) return "";
  const preview = entries.slice(0, 3).map(([k, v]) => `${k}=${v}`).join(", ");
  return entries.length > 3 ? `${preview} ...` : preview;
};

const parseValLabelsInput = (text: string): Record<string, string> => {
  const out: Record<string, string> = {};
  for (const part of text.split(/[,，;\n]/)) {
    const trimmed = part.trim();
    if (!trimmed || !trimmed.includes("=")) continue;
    const [k, ...rest] = trimmed.split("=");
    const key = k.trim();
    const val = rest.join("=").trim();
    if (key && val) out[key] = val;
  }
  return out;
};

export const Step1Import: React.FC<Props> = ({ state, onStateChange, notify }) => {
  const fileRef = useRef<HTMLInputElement>(null);
  const [dragOver, setDragOver] = useState(false);
  const [busy, setBusy] = useState(false);

  // 维度编辑弹窗
  const [modalOpen, setModalOpen] = useState(false);
  const [editingDimIdx, setEditingDimIdx] = useState<number | null>(null);

  // 值标签行内编辑弹窗
  const [editingValCol, setEditingValCol] = useState<VariableMapping | null>(null);
  const [valLabelsDraft, setValLabelsDraft] = useState("");

  // AI 补充说明折叠
  const [showAiNote, setShowAiNote] = useState(false);
  const [aiDesc, setAiDesc] = useState("");

  const handleFile = async (file: File) => {
    setBusy(true);
    try {
      const next = await apiClient.uploadSurvey(file);
      onStateChange(next);
      notify(`已导入 ${file.name}（${next.dataset?.preview.total_rows ?? 0} 份问卷）`);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "上传失败", true);
    } finally {
      setBusy(false);
    }
  };

  const handleLoadDemo = async () => {
    setBusy(true);
    try {
      const next = await apiClient.loadDemoSurvey();
      onStateChange(next);
      notify("已加载内置 200 份示例问卷（仅用于功能体验）");
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "加载示例失败", true);
    } finally {
      setBusy(false);
    }
  };

  const handleMappingChange = async (
    spssName: string,
    patch: Partial<Pick<VariableMapping, "measure" | "role" | "value_labels">>
  ) => {
    if (!state.dataset) return;
    const updated = state.dataset.mappings.map((m) =>
      m.spss_name === spssName ? { ...m, ...patch } : m
    );
    try {
      const next = await apiClient.saveMappings(updated);
      onStateChange(next);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "更新字段属性失败", true);
    }
  };

  const openValLabelEditor = (m: VariableMapping) => {
    setEditingValCol(m);
    const text = Object.entries(m.value_labels || {})
      .map(([k, v]) => `${k}=${v}`)
      .join(", ");
    setValLabelsDraft(text);
  };

  const saveValLabelEditor = async () => {
    if (!editingValCol) return;
    const parsed = parseValLabelsInput(valLabelsDraft);
    await handleMappingChange(editingValCol.spss_name, { value_labels: parsed });
    notify(`已更新「${editingValCol.spss_name}」的值标签`);
    setEditingValCol(null);
  };

  const handleSaveDim = async (dim: ScaleDimensionConfig) => {
    const updated =
      editingDimIdx !== null
        ? state.dimensions.map((d, i) => (i === editingDimIdx ? dim : d))
        : [...state.dimensions, dim];
    const next = await apiClient.saveDimensions(updated);
    onStateChange(next);
    notify(editingDimIdx !== null ? `已更新维度 ${dim.label || dim.name}` : `已添加维度 ${dim.label || dim.name}`);
  };

  const handleDeleteDim = async (idx: number) => {
    const updated = state.dimensions.filter((_, i) => i !== idx);
    const next = await apiClient.saveDimensions(updated);
    onStateChange(next);
  };

  const handleAiParse = async () => {
    setBusy(true);
    try {
      const next = await apiClient.aiParseScale(aiDesc);
      onStateChange(next);
      notify(`AI 已自动识别 ${next.dimensions.length} 个量表维度与反向题`);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "AI 识别失败", true);
      throw e;
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <input
        ref={fileRef}
        type="file"
        accept=".xlsx,.xls,.csv,.sav"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) void handleFile(f);
          e.target.value = "";
        }}
      />

      {!state.dataset ? (
        <div className="lg-panel lg-fine-grid relative isolate p-8">
          <div
            className={`lg-dropzone ${dragOver ? "drag-over" : ""}`}
            onClick={() => fileRef.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragOver(false);
              const f = e.dataTransfer.files?.[0];
              if (f) void handleFile(f);
            }}
          >
            <div className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-[var(--brand-soft)] text-[var(--brand)]">
              <Upload className="size-6" />
            </div>
            <div className="mt-3 text-[15.5px] font-semibold text-[var(--foreground)]">
              将问卷文件（.xlsx / .csv / .sav）拖拽到此处，或点击选择本地文件
            </div>
            <div className="mt-1.5 text-[12.5px] text-[var(--muted-foreground)]">
              系统会自动识别作答时长、人口学分组、测谎题与量表题项，不占用 Q1 题号并自动转换李克特中文选项
            </div>
            <div className="mt-4 flex flex-wrap items-center justify-center gap-2 text-[11.5px] text-[var(--muted-foreground)]">
              <span className="reason-pill">.xlsx / .xls Excel 问卷</span>
              <span className="reason-pill">.csv 导出表</span>
              <span className="reason-pill">.sav SPSS 原生数据</span>
            </div>
          </div>

          <div className="mt-5 flex justify-center">
            <GlassButton
              size="sm"
              material="clear"
              icon={<Sparkles />}
              iconPosition="start"
              disabled={busy}
              onClick={handleLoadDemo}
            >
              暂时没有数据？体验内置教育心理学示例问卷
            </GlassButton>
          </div>
        </div>
      ) : (
        <>
          {/* 已导入状态：紧凑信息条 */}
          <div className="lg-banner info flex items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <FileSpreadsheet className="size-4.5 shrink-0" />
              <span>
                已导入文件：<strong>{state.dataset.file_name}</strong>（共{" "}
                <strong>{state.dataset.preview.total_rows}</strong> 份问卷，{" "}
                <strong>{state.dataset.preview.total_cols}</strong> 个字段）
              </span>
            </div>
            <GlassButton
              size="sm"
              material="tinted"
              className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
              icon={<RefreshCw />}
              iconPosition="start"
              disabled={busy}
              onClick={() => fileRef.current?.click()}
            >
              更换文件
            </GlassButton>
          </div>

          {/* 卡片 1：问卷字段与类型确认 */}
          <div className="lg-panel">
            <div className="lg-panel-title">
              <span>① 问卷字段识别与测量尺度确认</span>
              <span className="text-[12px] font-normal text-[var(--muted-foreground)]">
                可直接修改字段角色、测量尺度或点击补充组别值标签（如 1=对照班, 2=实验班）
              </span>
            </div>
            <div className="lg-table-wrap max-h-[270px]">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>SPSS 变量名</th>
                    <th>原始题干/列名</th>
                    <th>字段角色</th>
                    <th>测量尺度</th>
                    <th>值标签 (点击编辑)</th>
                  </tr>
                </thead>
                <tbody>
                  {state.dataset.mappings.map((m) => (
                    <tr key={m.spss_name}>
                      <td><strong>{m.spss_name}</strong></td>
                      <td>{m.original_name}</td>
                      <td>
                        <select
                          className="lg-select !py-1 !px-2 !text-[12px]"
                          value={m.role || "item"}
                          onChange={(e) =>
                            void handleMappingChange(m.spss_name, {
                              role: e.target.value as VariableMapping["role"],
                            })
                          }
                        >
                          <option value="item">量表题项</option>
                          <option value="demographic">分组/人口学</option>
                          <option value="score">前后测/总分</option>
                          <option value="meta">元信息/时长</option>
                          <option value="attention">测谎题</option>
                        </select>
                      </td>
                      <td>
                        <select
                          className="lg-select !py-1 !px-2 !text-[12px]"
                          value={m.measure}
                          onChange={(e) =>
                            void handleMappingChange(m.spss_name, {
                              measure: e.target.value as VariableMapping["measure"],
                            })
                          }
                        >
                          <option value="scale">连续数值 (Scale)</option>
                          <option value="nominal">分类分组 (Nominal)</option>
                          <option value="ordinal">定序等级 (Ordinal)</option>
                        </select>
                      </td>
                      <td>
                        <button
                          type="button"
                          className="cursor-pointer rounded-md border-0 bg-transparent px-2 py-1 text-[12px] font-medium text-[var(--brand)] hover:bg-[var(--brand-soft)]"
                          onClick={() => openValLabelEditor(m)}
                        >
                          {formatValLabelsSummary(m.value_labels) || "+ 补充值标签"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* 卡片 2：量表维度与反向计分设置 */}
          <div className="lg-panel">
            <div className="lg-panel-title">
              <span>② 量表维度与反向计分设置</span>
              <div className="flex flex-wrap items-center gap-4">
                <GlassButton
                  size="sm"
                  material="tinted"
                  className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                  icon={<Plus />}
                  iconPosition="start"
                  onClick={() => {
                    setEditingDimIdx(null);
                    setModalOpen(true);
                  }}
                >
                  手动新建维度
                </GlassButton>
                <GlassActionButton
                  aria-label="AI 自动划分维度与反向题"
                  size="sm"
                  material="tinted"
                  className="bg-[#0a6cff] text-white"
                  icon={<Sparkles className="size-3.5" />}
                  pendingLabel="AI 识别中"
                  successLabel="已划分维度"
                  resetAfter={2200}
                  disabled={busy}
                  onAction={handleAiParse}
                >
                  AI 自动划分维度与反向题
                </GlassActionButton>
              </div>
            </div>

            <div className="lg-table-wrap max-h-[210px]">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>中文名称</th>
                    <th>变量名</th>
                    <th>包含题项</th>
                    <th>反向计分题</th>
                    <th>计分方式</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {state.dimensions.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="!py-5 text-center text-[var(--muted-foreground)]">
                        尚未配置量表维度。可点击上方【AI 自动划分维度与反向题】或【手动新建维度】。
                      </td>
                    </tr>
                  ) : (
                    state.dimensions.map((d, idx) => (
                      <tr key={d.name}>
                        <td><strong>{d.label || d.name}</strong></td>
                        <td>{d.name}</td>
                        <td>{d.items.join(", ")} ({d.items.length} 题)</td>
                        <td>{d.reverse_items.join(", ") || "无"}</td>
                        <td>{d.min_val}-{d.max_val} ({d.aggregation === "mean" ? "均分" : "总分"})</td>
                        <td>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              className="lg-row-btn"
                              onClick={() => {
                                setEditingDimIdx(idx);
                                setModalOpen(true);
                              }}
                            >
                              <Edit2 className="size-3" />
                              <span>编辑</span>
                            </button>
                            <button
                              type="button"
                              aria-label="删除维度"
                              className="lg-row-btn lg-row-btn-danger"
                              onClick={() => void handleDeleteDim(idx)}
                            >
                              <Trash2 className="size-3" />
                              <span>删除</span>
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            <div className="mt-3">
              <button
                type="button"
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border-0 bg-transparent px-1.5 py-1 text-[12.5px] font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                onClick={() => setShowAiNote((s) => !s)}
              >
                {showAiNote ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
                <span>补充说明（可选：当题干未写明维度归属时可在此粘贴说明）</span>
              </button>
              {showAiNote && (
                <textarea
                  className="lg-textarea mt-2"
                  rows={2}
                  value={aiDesc}
                  placeholder="例如：Q1-Q4 为学习动机（Q3 反向），Q5-Q7 为自我效能感..."
                  onChange={(e) => setAiDesc(e.target.value)}
                />
              )}
            </div>
          </div>
        </>
      )}

      <DimensionModal
        open={modalOpen}
        mappings={state.dataset?.mappings ?? []}
        initial={editingDimIdx !== null ? state.dimensions[editingDimIdx] : null}
        onClose={() => setModalOpen(false)}
        onSave={handleSaveDim}
      />

      <GlassDialog
        open={Boolean(editingValCol)}
        onOpenChange={(open) => {
          if (!open) setEditingValCol(null);
        }}
      >
        <GlassDialogContent>
          <GlassDialogTitle>
            编辑值标签：{editingValCol?.original_name}
          </GlassDialogTitle>
          <GlassDialogDescription>
            请使用“编码=标签”并用逗号分隔，例如：1=对照班, 2=实验班（将同步写入 SPSS VALUE LABELS 语法）
          </GlassDialogDescription>
          <GlassInput
            size="sm"
            clearLabel="清空"
            value={valLabelsDraft}
            placeholder="1=男, 2=女"
            onValueChange={setValLabelsDraft}
          />
          <GlassDialogFooter>
            <GlassDialogClose variant="quiet">取消</GlassDialogClose>
            <GlassDialogClose
              variant="solid"
              onClick={() => {
                void saveValLabelEditor();
              }}
            >
              保存值标签
            </GlassDialogClose>
          </GlassDialogFooter>
        </GlassDialogContent>
      </GlassDialog>
    </>
  );
};
