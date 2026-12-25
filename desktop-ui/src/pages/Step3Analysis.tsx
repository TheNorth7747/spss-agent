import React, { useEffect, useMemo, useState } from "react";
import { ChevronDown, ChevronRight, Code2, Plus, Sparkles, Trash2, Wrench } from "lucide-react";
import { apiClient } from "../api/client";
import type { AnalysisPipelineConfig, SessionStateSnapshot } from "../api/types";
import { formatVarLabel } from "../utils/varLabel";
import type { PrimaryActionReporter } from "../components/stepPrimaryAction";
import { useStepPrimaryAction } from "../components/stepPrimaryAction";
import { GlassButton } from "@/components/liquid-glass/glass-button";
import { GlassTabs } from "@/components/liquid-glass/glass-tabs";
import { GlassInput } from "@/components/liquid-glass/glass-input";
import { Switch } from "@/components/liquid-glass/controls/Switch";

interface Props {
  state: SessionStateSnapshot;
  onStateChange: (next: SessionStateSnapshot) => void;
  onPrimaryActionChange?: PrimaryActionReporter;
  notify: (msg: string, isErr?: boolean) => void;
}

const toggleInList = (list: string[], val: string) =>
  list.includes(val) ? list.filter((x) => x !== val) : [...list, val];

export const Step3Analysis: React.FC<Props> = ({
  state,
  onStateChange,
  onPrimaryActionChange,
  notify,
}) => {
  const cols = state.available_columns;
  const mappings = state.dataset?.mappings ?? [];
  const dimensions = state.dimensions;
  const uniqMap = state.dataset?.column_unique_values ?? {};

  const [tab, setTab] = useState<"desc" | "diff" | "corr" | "reg" | "med">("desc");
  const [nlReq, setNlReq] = useState("");
  const [aiSyncedMsg, setAiSyncedMsg] = useState(false);
  const [showSyntax, setShowSyntax] = useState(false);
  const [showRawItems, setShowRawItems] = useState(false);
  const [busy, setBusy] = useState(false);

  // 1. 描述统计
  const [catVars, setCatVars] = useState<string[]>([]);
  const [contVars, setContVars] = useState<string[]>([]);

  // 2. 差异检验（支持 independent_t / paired_t / oneway_anova / ancova）
  const [diffType, setDiffType] = useState<"independent_t" | "paired_t" | "oneway_anova" | "ancova">("independent_t");
  const [diffGroup, setDiffGroup] = useState("");
  const [groupVal1, setGroupVal1] = useState<number>(1);
  const [groupVal2, setGroupVal2] = useState<number>(2);
  const [diffDeps, setDiffDeps] = useState<string[]>([]);
  const [diffCovs, setDiffCovs] = useState<string[]>([]);
  const [pairedLeft, setPairedLeft] = useState("");
  const [pairedRight, setPairedRight] = useState("");
  const [pairedPairs, setPairedPairs] = useState<Array<[string, string]>>([]);

  // 3. 相关分析
  const [corrMethod, setCorrMethod] = useState<"pearson" | "spearman">("pearson");
  const [corrVars, setCorrVars] = useState<string[]>([]);

  // 4. 多层回归（blocks: string[][]）
  const [regDep, setRegDep] = useState("");
  const [regBlocks, setRegBlocks] = useState<string[][]>([[], []]);

  // 5. 中介效应
  const [medX, setMedX] = useState("");
  const [medY, setMedY] = useState("");
  const [medM, setMedM] = useState<string[]>([]);
  const [medCovs, setMedCovs] = useState<string[]>([]);
  const [medXType, setMedXType] = useState<"continuous" | "binary" | "multicategorical">("continuous");
  const [medStd, setMedStd] = useState(false);
  const [medBoot, setMedBoot] = useState(5000);
  const [includeSpssCharts, setIncludeSpssCharts] = useState(false);

  // 变量优先排序：合成维度 -> 分组/前后测总分 -> 元信息/单题
  const { priorityCols, rawItemCols, nominalCols, continuousCols } = useMemo(() => {
    const dimNames = new Set(dimensions.map((d) => d.name));
    const mapBySpss = new Map(mappings.map((m) => [m.spss_name, m]));

    const prio: string[] = [];
    const raw: string[] = [];
    const nom: string[] = [];
    const cont: string[] = [];

    for (const c of cols) {
      if (dimNames.has(c)) {
        prio.push(c);
        cont.push(c);
        continue;
      }
      const m = mapBySpss.get(c);
      if (m && (m.role === "demographic" || m.role === "score")) {
        prio.push(c);
      } else {
        raw.push(c);
      }
      if (m && (m.measure === "nominal" || m.role === "demographic")) {
        nom.push(c);
      }
      if (m && (m.measure === "scale" || m.role === "score") && m.role !== "meta") {
        cont.push(c);
      }
    }
    return { priorityCols: prio, rawItemCols: raw, nominalCols: nom, continuousCols: cont };
  }, [cols, mappings, dimensions]);

  const orderedCols = useMemo(() => [...priorityCols, ...rawItemCols], [priorityCols, rawItemCols]);

  // 当已有 pipeline_config 时自动同步回表单；否则按字段角色智能预选
  useEffect(() => {
    const cfg = state.pipeline_config;
    if (cfg) {
      setCatVars(cfg.descriptives?.categorical_vars ?? []);
      setContVars(cfg.descriptives?.continuous_vars ?? []);
      if (cfg.differences && cfg.differences.length > 0) {
        const d = cfg.differences[0];
        setDiffType(d.test_type);
        setDiffGroup(d.group_var || "");
        if (d.group_values && d.group_values.length >= 2) {
          setGroupVal1(Number(d.group_values[0]));
          setGroupVal2(Number(d.group_values[1]));
        }
        setDiffDeps(d.dependent_vars ?? []);
        setDiffCovs(d.covariates ?? []);
        setPairedPairs(d.paired_vars ?? []);
      } else {
        setDiffDeps([]);
        setDiffCovs([]);
        setPairedPairs([]);
      }
      if (cfg.correlations && cfg.correlations.length > 0) {
        setCorrMethod(cfg.correlations[0].method);
        setCorrVars(cfg.correlations[0].variables ?? []);
      } else {
        setCorrVars([]);
      }
      if (cfg.regressions && cfg.regressions.length > 0) {
        setRegDep(cfg.regressions[0].dependent_var);
        setRegBlocks(cfg.regressions[0].blocks.length > 0 ? cfg.regressions[0].blocks : [[], []]);
      } else {
        setRegBlocks([[], []]);
      }
      if (cfg.mediations && cfg.mediations.length > 0) {
        const m = cfg.mediations[0];
        setMedX(m.x);
        setMedY(m.y);
        setMedM(m.mediators ?? []);
        setMedCovs(m.covariates ?? []);
        setMedXType(m.x_type);
        setMedStd(m.standardize_continuous);
        setMedBoot(m.bootstrap_samples);
      } else {
        setMedM([]);
        setMedCovs([]);
      }
      setIncludeSpssCharts(Boolean(cfg.include_spss_charts));
      return;
    }

    if (!diffGroup && nominalCols.length > 0) {
      setDiffGroup(nominalCols[0]);
    }
    if (!regDep && continuousCols.length > 0) {
      setRegDep(continuousCols[continuousCols.length - 1]);
    }
    if (!medX && continuousCols.length > 0) {
      setMedX(continuousCols[0]);
    }
    if (!medY && continuousCols.length > 0) {
      setMedY(continuousCols[continuousCols.length - 1]);
    }
    if (!pairedLeft && continuousCols.length >= 2) {
      setPairedLeft(continuousCols[0]);
      setPairedRight(continuousCols[1]);
    }
  }, [state.pipeline_config, cols.join(","), nominalCols.join(","), continuousCols.join(",")]);

  // 独立样本 T 检验选中分组变量时，自动提取前两个数值编码
  useEffect(() => {
    if (!diffGroup) return;
    const u = uniqMap[diffGroup];
    if (u && u.length >= 2) {
      const n1 = Number(u[0]);
      const n2 = Number(u[1]);
      if (!Number.isNaN(n1) && !Number.isNaN(n2)) {
        setGroupVal1(n1);
        setGroupVal2(n2);
      }
    }
  }, [diffGroup]);

  const descReady = catVars.length > 0 || contVars.length > 0;
  const diffReady =
    diffType === "paired_t"
      ? pairedPairs.length > 0
      : Boolean(diffGroup) && diffDeps.length > 0 && (diffType !== "ancova" || diffCovs.length > 0);
  const corrReady = corrVars.length >= 2;
  const validRegBlocks = regBlocks.filter((blk) => blk.length > 0);
  const regReady = Boolean(regDep) && validRegBlocks.length > 0;
  const medReady = Boolean(medX) && Boolean(medY) && medM.length > 0;

  const readyModulesSummary = [
    descReady && "描述统计",
    diffReady && "差异检验",
    corrReady && "相关分析",
    regReady && `分层回归 (${validRegBlocks.length} 层)`,
    medReady && "中介效应",
  ].filter(Boolean) as string[];

  const renderVarChecklist = (selected: string[], onToggle: (col: string) => void) => (
    <div className="lg-checklist">
      {priorityCols.map((c) => (
        <label className="lg-check-item" key={`p-${c}`}>
          <input type="checkbox" checked={selected.includes(c)} onChange={() => onToggle(c)} />
          <span><strong>{formatVarLabel(c, mappings, dimensions)}</strong></span>
        </label>
      ))}
      {rawItemCols.length > 0 && (
        <div className="mt-1 border-t border-dashed border-[var(--border)] pt-1">
          <button
            type="button"
            className="inline-flex cursor-pointer items-center gap-1 rounded border-0 bg-transparent px-1 py-0.5 text-[11.5px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            onClick={() => setShowRawItems((s) => !s)}
          >
            {showRawItems ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
            <span>原始单题与元信息字段 ({rawItemCols.length})</span>
          </button>
          {showRawItems &&
            rawItemCols.map((c) => (
              <label className="lg-check-item" key={`r-${c}`}>
                <input type="checkbox" checked={selected.includes(c)} onChange={() => onToggle(c)} />
                <span className="text-[var(--muted-foreground)]">{formatVarLabel(c, mappings, dimensions)}</span>
              </label>
            ))}
        </div>
      )}
    </div>
  );

  const handleCompile = async () => {
    if (readyModulesSummary.length === 0) {
      notify("请至少完整配置一项统计分析模块", true);
      throw new Error("未配置统计分析模块");
    }

    const payload: AnalysisPipelineConfig = {
      descriptives: descReady ? { categorical_vars: catVars, continuous_vars: contVars } : null,
      differences: diffReady
        ? [
            diffType === "paired_t"
              ? { test_type: "paired_t", dependent_vars: [], paired_vars: pairedPairs, covariates: [] }
              : {
                  test_type: diffType,
                  group_var: diffGroup,
                  group_values: [groupVal1, groupVal2],
                  dependent_vars: diffDeps,
                  covariates: diffType === "ancova" ? diffCovs : [],
                },
          ]
        : [],
      correlations: corrReady ? [{ variables: corrVars, method: corrMethod, two_tailed: true }] : [],
      regressions: regReady
        ? [{ dependent_var: regDep, blocks: validRegBlocks, include_vif: true, standardized: true }]
        : [],
      mediations: medReady
        ? [
            {
              x: medX,
              mediators: medM,
              y: medY,
              covariates: medCovs,
              x_type: medXType,
              x_is_multicategorical: medXType === "multicategorical",
              standardize_continuous: medStd,
              bootstrap_samples: Number(medBoot),
            },
          ]
        : [],
      include_spss_charts: includeSpssCharts,
    };

    setBusy(true);
    try {
      const next = await apiClient.compilePipeline(payload);
      onStateChange(next);
      notify(`分析方案编译成功（共包含 ${readyModulesSummary.join("、")}）`);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "编译失败", true);
      throw e;
    } finally {
      setBusy(false);
    }
  };

  useStepPrimaryAction(onPrimaryActionChange, {
    id: "compile",
    label: "生成分析方案",
    icon: <Wrench className="size-3.5" />,
    pendingLabel: "编译方案中",
    successLabel: "方案已就绪",
    resetAfter: 2200,
    tone: "brand",
    disabled: busy || readyModulesSummary.length === 0,
    hint: "请先完整配置至少一项统计分析模块",
    run: handleCompile,
  });

  const handleAiPlan = async () => {
    if (!nlReq.trim()) {
      notify("请先用大白话输入您的研究分析需求", true);
      return;
    }
    setBusy(true);
    try {
      const next = await apiClient.aiPlanAnalysis(nlReq);
      onStateChange(next);
      setAiSyncedMsg(true);
      notify("AI 已生成分析方案并同步勾选至下方各选项卡");
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "AI 规划失败", true);
    } finally {
      setBusy(false);
    }
  };

  const diffGroupMap = mappings.find((m) => m.spss_name === diffGroup);

  return (
    <>
      <div className="lg-panel">
        <div className="lg-panel-title">🤖 用大白话告诉 AI 您想做什么分析（可选）</div>
        <div className="flex items-center gap-3">
          <GlassInput
            size="sm"
            className="flex-1"
            clearLabel="清空"
            value={nlReq}
            placeholder="例如：统计性别和组别分布，比较实验班与对照班后测差异（控制前测），并检验学习动机通过自我效能感对心理健康的中介效应"
            onValueChange={setNlReq}
          />
          <GlassButton
            size="sm"
            material="tinted"
            className="shrink-0 bg-neutral-900 text-white dark:bg-white dark:text-neutral-950"
            icon={<Sparkles />}
            iconPosition="start"
            disabled={busy}
            onClick={handleAiPlan}
          >
            AI 自动规划
          </GlassButton>
        </div>
        {aiSyncedMsg && (
          <div className="lg-banner info mt-3 !py-2 !px-3 text-[12.5px]">
            ✨ AI 已为您勾选下方分析模块，您可以在各选项卡中核对或微调后重新点击【生成分析方案】。
          </div>
        )}
      </div>

      <div className="lg-panel flex flex-col gap-3.5">
        <div className="overflow-x-auto pb-0.5">
          <GlassTabs
            size="sm"
            aria-label="统计分析模块"
            value={tab}
            onValueChange={setTab}
            options={[
              { value: "desc", label: <span className="inline-flex items-center gap-1.5">1. 样本表征 {descReady && <span className="tab-dot" />}</span> },
              { value: "diff", label: <span className="inline-flex items-center gap-1.5">2. 差异检验 {diffReady && <span className="tab-dot" />}</span> },
              { value: "corr", label: <span className="inline-flex items-center gap-1.5">3. 相关分析 {corrReady && <span className="tab-dot" />}</span> },
              { value: "reg", label: <span className="inline-flex items-center gap-1.5">4. 分层回归 {regReady && <span className="tab-dot" />}</span> },
              { value: "med", label: <span className="inline-flex items-center gap-1.5">5. 中介效应 {medReady && <span className="tab-dot" />}</span> },
            ]}
          />
        </div>

        {/* Tab 1: 样本表征 */}
        {tab === "desc" && (
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12.5px] text-[var(--muted-foreground)]">勾选变量即自动纳入样本描述统计表</span>
              <GlassButton
                size="sm"
                material="clear"
                onClick={() => {
                  setCatVars([]);
                  setContVars([]);
                }}
              >
                清空本项配置
              </GlassButton>
            </div>
            <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
              <div>
                <label className="field-label">分类人口学变量（计算人数与百分比）</label>
                {renderVarChecklist(catVars, (c) => setCatVars((p) => toggleInList(p, c)))}
              </div>
              <div>
                <label className="field-label">连续量表/分数变量（计算均值 M 与标准差 SD）</label>
                {renderVarChecklist(contVars, (c) => setContVars((p) => toggleInList(p, c)))}
              </div>
            </div>
          </div>
        )}

        {/* Tab 2: 差异检验 */}
        {tab === "diff" && (
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12.5px] text-[var(--muted-foreground)]">选择检验方法与对应变量后自动启用</span>
              <GlassButton
                size="sm"
                material="clear"
                onClick={() => {
                  setDiffDeps([]);
                  setDiffCovs([]);
                  setPairedPairs([]);
                }}
              >
                清空本项配置
              </GlassButton>
            </div>

            <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
              <div>
                <label className="field-label">检验方法</label>
                <select
                  className="lg-select"
                  value={diffType}
                  onChange={(e) => setDiffType(e.target.value as typeof diffType)}
                >
                  <option value="independent_t">独立样本 T 检验（两组比较，如实验班 vs 对照班）</option>
                  <option value="paired_t">配对样本 T 检验（同一批样本的前测 vs 后测）</option>
                  <option value="oneway_anova">单因素方差分析 ONEWAY（三组及以上比较）</option>
                  <option value="ancova">协方差分析 ANCOVA（控制前测分数比较后测差异）</option>
                </select>
              </div>
              {diffType !== "paired_t" && (
                <div>
                  <label className="field-label">分组变量（优先显示分类变量）</label>
                  <select className="lg-select" value={diffGroup} onChange={(e) => setDiffGroup(e.target.value)}>
                    <option value="">请选择分组变量...</option>
                    {orderedCols.map((c) => (
                      <option key={c} value={c}>{formatVarLabel(c, mappings, dimensions)}</option>
                    ))}
                  </select>
                </div>
              )}
            </div>

            {diffType === "independent_t" && diffGroup && (
              <div className="lg-banner info flex flex-wrap items-center gap-3 !py-2 !px-3 text-[12.5px]">
                <span>对比分组编码确认：</span>
                <label className="inline-flex items-center gap-1.5">
                  组 1 编码：
                  <input
                    className="lg-input !w-[74px] !py-1 !px-2"
                    type="number"
                    value={groupVal1}
                    onChange={(e) => setGroupVal1(Number(e.target.value))}
                  />
                  {diffGroupMap?.value_labels?.[String(groupVal1)] && `(${diffGroupMap.value_labels[String(groupVal1)]})`}
                </label>
                <span>vs</span>
                <label className="inline-flex items-center gap-1.5">
                  组 2 编码：
                  <input
                    className="lg-input !w-[74px] !py-1 !px-2"
                    type="number"
                    value={groupVal2}
                    onChange={(e) => setGroupVal2(Number(e.target.value))}
                  />
                  {diffGroupMap?.value_labels?.[String(groupVal2)] && `(${diffGroupMap.value_labels[String(groupVal2)]})`}
                </label>
              </div>
            )}

            {diffType === "paired_t" ? (
              <div className="lg-panel-subtle">
                <div className="flex flex-wrap items-end gap-3">
                  <div className="min-w-[180px] flex-1">
                    <label className="field-label">前测变量</label>
                    <select className="lg-select" value={pairedLeft} onChange={(e) => setPairedLeft(e.target.value)}>
                      <option value="">请选择...</option>
                      {orderedCols.map((c) => <option key={c} value={c}>{formatVarLabel(c, mappings, dimensions)}</option>)}
                    </select>
                  </div>
                  <div className="min-w-[180px] flex-1">
                    <label className="field-label">后测变量</label>
                    <select className="lg-select" value={pairedRight} onChange={(e) => setPairedRight(e.target.value)}>
                      <option value="">请选择...</option>
                      {orderedCols.map((c) => <option key={c} value={c}>{formatVarLabel(c, mappings, dimensions)}</option>)}
                    </select>
                  </div>
                  <GlassButton
                    size="sm"
                    material="tinted"
                    className="bg-[#0a6cff] text-white"
                    icon={<Plus />}
                    iconPosition="start"
                    onClick={() => {
                      if (pairedLeft && pairedRight && pairedLeft !== pairedRight) {
                        setPairedPairs([...pairedPairs, [pairedLeft, pairedRight]]);
                      }
                    }}
                  >
                    添加配对
                  </GlassButton>
                </div>
                {pairedPairs.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {pairedPairs.map(([l, r], idx) => (
                      <span key={idx} className="reason-pill">
                        {formatVarLabel(l, mappings, dimensions)} ↔ {formatVarLabel(r, mappings, dimensions)}
                        <Trash2
                          className="size-3 cursor-pointer text-[var(--danger)]"
                          onClick={() => setPairedPairs(pairedPairs.filter((_, i) => i !== idx))}
                        />
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
                <div>
                  <label className="field-label">因变量（多选）</label>
                  {renderVarChecklist(diffDeps, (c) => setDiffDeps((p) => toggleInList(p, c)))}
                </div>
                {diffType === "ancova" && (
                  <div>
                    <label className="field-label">协变量（如前测总分，必选）</label>
                    {renderVarChecklist(diffCovs, (c) => setDiffCovs((p) => toggleInList(p, c)))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* Tab 3: 相关分析 */}
        {tab === "corr" && (
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12.5px] text-[var(--muted-foreground)]">至少勾选 2 个核心变量即自动生成相关矩阵</span>
              <GlassButton size="sm" material="clear" onClick={() => setCorrVars([])}>
                清空本项配置
              </GlassButton>
            </div>
            <div>
              <label className="field-label">相关计算方法</label>
              <select className="lg-select" value={corrMethod} onChange={(e) => setCorrMethod(e.target.value as "pearson" | "spearman")}>
                <option value="pearson">Pearson 相关（正态连续变量推荐）</option>
                <option value="spearman">Spearman 秩相关（非正态/等级变量）</option>
              </select>
            </div>
            <div>
              <label className="field-label">参与两两相关的核心变量（至少 2 个）</label>
              {renderVarChecklist(corrVars, (c) => setCorrVars((p) => toggleInList(p, c)))}
            </div>
          </div>
        )}

        {/* Tab 4: 多层回归 */}
        {tab === "reg" && (
          <div className="flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[12.5px] text-[var(--muted-foreground)]">支持多层嵌套回归（自动计算 R²、ΔR²、β 与 VIF 共线性诊断）</span>
              <div className="flex items-center gap-2">
                <GlassButton
                  size="sm"
                  material="tinted"
                  className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                  icon={<Plus />}
                  iconPosition="start"
                  onClick={() => setRegBlocks([...regBlocks, []])}
                >
                  添加新层级
                </GlassButton>
                <GlassButton size="sm" material="clear" onClick={() => setRegBlocks([[], []])}>
                  清空本项配置
                </GlassButton>
              </div>
            </div>
            <div>
              <label className="field-label">因变量 Y</label>
              <select className="lg-select" value={regDep} onChange={(e) => setRegDep(e.target.value)}>
                <option value="">请选择因变量...</option>
                {orderedCols.map((c) => (
                  <option key={c} value={c}>{formatVarLabel(c, mappings, dimensions)}</option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
              {regBlocks.map((blk, bIdx) => (
                <div key={bIdx} className="lg-panel-subtle">
                  <div className="mb-2 flex items-center justify-between">
                    <strong className="text-[13px]">
                      第 {bIdx + 1} 层{bIdx === 0 ? "（如控制变量）" : bIdx === 1 ? "（核心预测变量）" : ""}
                    </strong>
                    {regBlocks.length > 1 && (
                      <button
                        type="button"
                        className="cursor-pointer rounded border-0 bg-transparent p-1 text-[var(--danger)] hover:bg-[var(--danger-bg)]"
                        onClick={() => setRegBlocks(regBlocks.filter((_, i) => i !== bIdx))}
                        aria-label={`删除第 ${bIdx + 1} 层`}
                      >
                        <Trash2 className="size-3.5" />
                      </button>
                    )}
                  </div>
                  {renderVarChecklist(blk, (c) =>
                    setRegBlocks(regBlocks.map((arr, i) => (i === bIdx ? toggleInList(arr, c) : arr)))
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Tab 5: 中介效应 */}
        {tab === "med" && (
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12.5px] text-[var(--muted-foreground)]">选定 X、M（搭桥变量）和 Y 即自动启用（温忠麟三步法 + PROCESS Model 4）</span>
              <GlassButton
                size="sm"
                material="clear"
                onClick={() => {
                  setMedM([]);
                  setMedCovs([]);
                }}
              >
                清空本项配置
              </GlassButton>
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <div>
                <label className="field-label">自变量 X</label>
                <select className="lg-select" value={medX} onChange={(e) => setMedX(e.target.value)}>
                  <option value="">请选择...</option>
                  {orderedCols.map((c) => <option key={c} value={c}>{formatVarLabel(c, mappings, dimensions)}</option>)}
                </select>
              </div>
              <div>
                <label className="field-label">因变量 Y</label>
                <select className="lg-select" value={medY} onChange={(e) => setMedY(e.target.value)}>
                  <option value="">请选择...</option>
                  {orderedCols.map((c) => <option key={c} value={c}>{formatVarLabel(c, mappings, dimensions)}</option>)}
                </select>
              </div>
              <div>
                <label className="field-label">X 类型（多分类自动注入 /mcx=1）</label>
                <select className="lg-select" value={medXType} onChange={(e) => setMedXType(e.target.value as typeof medXType)}>
                  <option value="continuous">连续自变量</option>
                  <option value="binary">二分类自变量</option>
                  <option value="multicategorical">多分类自变量 (/mcx=1)</option>
                </select>
              </div>
            </div>
            <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
              <div>
                <label className="field-label">中介变量 M（搭桥变量，支持多选并行中介）</label>
                {renderVarChecklist(medM, (c) => setMedM((p) => toggleInList(p, c)))}
              </div>
              <div>
                <label className="field-label">控制变量 / 协变量（可选）</label>
                {renderVarChecklist(medCovs, (c) => setMedCovs((p) => toggleInList(p, c)))}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-6 pt-1">
              <Switch
                size="sm"
                label="标准化连续变量（自动保护分类 X 不被标准化）"
                checked={medStd}
                onChange={setMedStd}
              />
              <div className="flex items-center gap-2 text-[13px]">
                <span>Bootstrap 次数：</span>
                <input
                  className="lg-input !w-[100px]"
                  type="number"
                  step={500}
                  value={medBoot}
                  onChange={(e) => setMedBoot(Number(e.target.value))}
                />
              </div>
            </div>
          </div>
        )}
      </div>

      <div className="lg-panel flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className={`font-semibold ${state.oms_balanced ? "text-[var(--success)]" : "text-[var(--muted-foreground)]"}`}>
              {state.oms_balanced ? "✅ SPSS 分析方案已编译就绪（OMS 双轨闭合校验通过）" : "配置完成后请点击右下角【生成分析方案】"}
            </div>
            <div className="mt-0.5 text-[12px] text-[var(--muted-foreground)]">
              即将编译模块：{readyModulesSummary.length > 0 ? readyModulesSummary.join(" + ") : "尚未配置任何分析模块"}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <Switch
              size="sm"
              label="同步在 SPSS (.spv) 中生成原生图表"
              checked={includeSpssCharts}
              onChange={setIncludeSpssCharts}
            />
            <GlassButton
              size="sm"
              material="tinted"
              className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
              icon={<Code2 />}
              iconPosition="start"
              onClick={() => setShowSyntax((s) => !s)}
            >
              {showSyntax ? "收起语法" : "预览 SPSS 语法"}
            </GlassButton>
          </div>
        </div>
        {showSyntax && state.generated_syntax && (
          <pre className="syntax-box">{state.generated_syntax}</pre>
        )}
      </div>
    </>
  );
};
