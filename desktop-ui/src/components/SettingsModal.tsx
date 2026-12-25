import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight, FileText, Plus, Search, X } from "lucide-react";
import { apiClient } from "../api/client";
import type {
  AppSettings,
  BuiltinProviderMeta,
  LLMProvidersPayload,
  LLMProviderView,
} from "../api/types";
import { GlassButton } from "@/components/liquid-glass/glass-button";
import { followGlass } from "@/components/liquid-glass/glass-layer";
import { GlassTabs } from "@/components/liquid-glass/glass-tabs";

interface Props {
  open: boolean;
  initialTab?: "llm" | "spss";
  onClose: () => void;
  onSaved: (settings: AppSettings) => void;
  onProvidersUpdated?: (payload: LLMProvidersPayload) => void;
  notify: (msg: string, isErr?: boolean) => void;
}

export const SettingsModal: React.FC<Props> = ({
  open,
  initialTab = "llm",
  onClose,
  onSaved,
  onProvidersUpdated,
  notify,
}) => {
  const [activeTab, setActiveTab] = useState<"llm" | "spss">(initialTab);
  const [tabDirection, setTabDirection] = useState<"right" | "left">("right");
  const [kindDirection, setKindDirection] = useState<"right" | "left">("right");
  const [hasSwitchedTab, setHasSwitchedTab] = useState(false);
  const [hasSwitchedKind, setHasSwitchedKind] = useState(false);
  const [bodyHeight, setBodyHeight] = useState<number | null>(null);
  const sheetRef = useRef<HTMLDivElement>(null);
  const bodyInnerRef = useRef<HTMLDivElement>(null);

  // 1. 模型设置状态
  const [registry, setRegistry] = useState<LLMProvidersPayload | null>(null);
  const [editorOpen, setEditorOpen] = useState<boolean>(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [kind, setKind] = useState<"builtin" | "custom">("builtin");
  const [providerType, setProviderType] = useState<string>("deepseek");
  const [customName, setCustomName] = useState<string>("");
  const [apiKey, setApiKey] = useState<string>("");
  const [baseUrl, setBaseUrl] = useState<string>("");
  const [retryPolicy, setRetryPolicy] = useState<"default" | "aggressive" | "none">("default");
  const [models, setModels] = useState<string[]>([]);
  const [defaultModel, setDefaultModel] = useState<string>("");
  const [showAdvanced, setShowAdvanced] = useState<boolean>(false);
  const [addingModel, setAddingModel] = useState<boolean>(false);
  const [newModelInput, setNewModelInput] = useState<string>("");
  const [fetchedModels, setFetchedModels] = useState<string[]>([]);
  const [fetchingModels, setFetchingModels] = useState<boolean>(false);
  const [savingLlm, setSavingLlm] = useState<boolean>(false);

  // 2. 本地 SPSS 环境状态
  const [spssForm, setSpssForm] = useState<AppSettings>({
    spss_executable_path: "",
    spss_available: false,
    process_macro_path: "",
    llm_api_key: "",
    llm_base_url: "https://api.openai.com/v1",
    llm_model: "gpt-4o-mini",
    workspace_dir: "",
  });
  const [savingSpss, setSavingSpss] = useState(false);

  const openNewForm = (catalog: BuiltinProviderMeta[]) => {
    setEditingId(null);
    setKind("builtin");
    const first = catalog[0]?.key || "deepseek";
    setProviderType(first);
    setCustomName("");
    setApiKey("");
    setBaseUrl("");
    setRetryPolicy("default");
    setModels([]);
    setDefaultModel(catalog[0]?.default_model || "");
    setFetchedModels([]);
    setAddingModel(false);
    setNewModelInput("");
    setShowAdvanced(false);
    setEditorOpen(true);
  };

  const loadIntoForm = (item: LLMProviderView) => {
    setEditingId(item.id);
    setKind(item.kind);
    if (item.kind === "builtin") {
      setProviderType(item.provider_type || "deepseek");
      setCustomName("");
      setDefaultModel(item.default_model || item.effective_model || "");
    } else {
      setCustomName(item.name);
      setDefaultModel(item.default_model || "");
    }
    setApiKey(item.api_key || "");
    setBaseUrl(item.base_url || "");
    setRetryPolicy(item.retry_policy || "default");
    setModels(item.models || []);
    setFetchedModels([]);
    setAddingModel(false);
    setShowAdvanced(Boolean(item.base_url || (item.models && item.models.length > 0)));
    setEditorOpen(true);
  };

  useEffect(() => {
    if (!open) {
      setBodyHeight(null);
      setHasSwitchedTab(false);
      setHasSwitchedKind(false);
      return;
    }
    setActiveTab(initialTab);
    setEditorOpen(false);
    setHasSwitchedTab(false);
    setHasSwitchedKind(false);
    apiClient
      .getLlmProviders()
      .then((res) => setRegistry(res))
      .catch((e) => notify(e.message, true));

    apiClient
      .getSettings()
      .then(setSpssForm)
      .catch((e) => notify(e.message, true));
  }, [open, initialTab]);

  useLayoutEffect(() => {
    if (!open) return;
    const inner = bodyInnerRef.current;
    if (!inner) return;

    const computeTargetHeight = () => {
      const maxH = Math.max(220, Math.floor(window.innerHeight * 0.86 - 76));
      return Math.min(Math.ceil(inner.scrollHeight), maxH);
    };

    // 打开弹窗首帧直接落位，后续高度变化再触发平滑变形与 Glass 重测
    setBodyHeight(computeTargetHeight());

    let ready = false;
    const rafId = window.requestAnimationFrame(() => {
      ready = true;
    });

    const ro = new ResizeObserver(() => {
      const nextH = computeTargetHeight();
      if (ready && sheetRef.current) {
        followGlass(sheetRef.current);
      }
      setBodyHeight((prev) => (prev === nextH ? prev : nextH));
    });
    ro.observe(inner);

    const onWindowResize = () => {
      const nextH = computeTargetHeight();
      setBodyHeight((prev) => (prev === nextH ? prev : nextH));
    };
    window.addEventListener("resize", onWindowResize);

    return () => {
      window.cancelAnimationFrame(rafId);
      ro.disconnect();
      window.removeEventListener("resize", onWindowResize);
    };
  }, [open]);

  if (!open) return null;

  const catalog = registry?.builtin_catalog || [];
  const selectedBuiltin = catalog.find((c) => c.key === providerType);
  const editingExisting = registry?.providers.find((p) => p.id === editingId);

  const handleTabChange = (nextTab: "llm" | "spss") => {
    if (nextTab === activeTab) return;
    setTabDirection(nextTab === "spss" ? "right" : "left");
    setHasSwitchedTab(true);
    setActiveTab(nextTab);
  };

  const handleSwitchKind = (nextKind: "builtin" | "custom") => {
    if (nextKind === kind) return;
    setKindDirection(nextKind === "custom" ? "right" : "left");
    setHasSwitchedKind(true);
    setKind(nextKind);
    setFetchedModels([]);
    if (!editingId) {
      if (nextKind === "custom") {
        setDefaultModel("");
        setBaseUrl("");
      } else {
        const meta = catalog.find((c) => c.key === providerType);
        setDefaultModel(meta?.default_model || "");
      }
    }
  };

  const handleFetchModels = async () => {
    const targetUrl =
      baseUrl.trim() ||
      (kind === "builtin" ? selectedBuiltin?.default_base_url || "" : "");
    if (!targetUrl) {
      notify("请先填写 API 地址或选择内置提供商", true);
      return;
    }
    setFetchingModels(true);
    try {
      const res = await apiClient.fetchLlmModels({
        base_url: targetUrl,
        api_key: apiKey,
        provider_type: kind === "builtin" ? providerType : null,
        provider_id: editingId,
      });
      setFetchedModels(res.models);
      if (res.models.length === 0) {
        notify("接口未返回任何可用模型", true);
      } else {
        notify(`已获取 ${res.models.length} 个可用模型，点击即可加入目录`);
      }
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "获取可用模型失败", true);
    } finally {
      setFetchingModels(false);
    }
  };

  const handleAddManualModel = () => {
    const id = newModelInput.trim();
    if (!id) return;
    if (!models.includes(id)) {
      const next = [...models, id];
      setModels(next);
      if (!defaultModel) setDefaultModel(id);
    }
    setNewModelInput("");
    setAddingModel(false);
  };

  const toggleFetchedModel = (id: string) => {
    if (models.includes(id)) {
      setModels(models.filter((m) => m !== id));
    } else {
      const next = [...models, id];
      setModels(next);
      if (!defaultModel) setDefaultModel(id);
    }
  };

  const handleSaveLlm = async () => {
    const name =
      kind === "builtin"
        ? selectedBuiltin?.name || providerType
        : customName.trim();
    if (!name) {
      notify("请填写显示名称", true);
      return;
    }
    if (kind === "custom" && !baseUrl.trim()) {
      notify("自定义模型 API 必须填写 API 地址", true);
      return;
    }

    setSavingLlm(true);
    try {
      const nextReg = await apiClient.upsertLlmProvider({
        id: editingId,
        name,
        kind,
        provider_type: kind === "builtin" ? providerType : null,
        api_key: apiKey,
        base_url: baseUrl,
        retry_policy: retryPolicy,
        models,
        default_model:
          defaultModel.trim() ||
          models[0] ||
          (kind === "builtin" ? selectedBuiltin?.default_model || "" : ""),
        env_var: kind === "builtin" ? selectedBuiltin?.env_var || null : null,
        set_active: true,
      });
      setRegistry(nextReg);
      onProvidersUpdated?.(nextReg);
      const updatedSettings = await apiClient.getSettings();
      onSaved(updatedSettings);
      setEditorOpen(false);
      setEditingId(null);
      notify(`已保存并启用「${name}」`);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "保存模型配置失败", true);
    } finally {
      setSavingLlm(false);
    }
  };

  const handleDeleteProvider = async (p: LLMProviderView) => {
    try {
      const nextReg = await apiClient.deleteLlmProvider(p.id);
      setRegistry(nextReg);
      onProvidersUpdated?.(nextReg);
      if (editingId === p.id) {
        setEditorOpen(false);
        setEditingId(null);
      }
      const updatedSettings = await apiClient.getSettings();
      onSaved(updatedSettings);
      notify(`已删除「${p.name}」`);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "删除失败", true);
    }
  };

  const handleActivateProvider = async (p: LLMProviderView) => {
    try {
      const nextReg = await apiClient.setActiveLlm(p.id, p.effective_model);
      setRegistry(nextReg);
      onProvidersUpdated?.(nextReg);
      const updatedSettings = await apiClient.getSettings();
      onSaved(updatedSettings);
      notify(`当前模型已切换为：${p.name} (${p.effective_model})`);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "切换失败", true);
    }
  };

  const handleOpenConfig = async () => {
    try {
      await apiClient.openLlmConfigFile();
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "打开配置文件失败", true);
    }
  };

  const handleScanSpss = async () => {
    try {
      const res = await apiClient.scanSpss();
      if (res.found.length > 0) {
        setSpssForm((prev) => ({ ...prev, spss_executable_path: res.found[0] }));
        notify(`已自动检测到本机 SPSS：${res.found[0]}`);
      } else {
        notify("未在默认安装目录找到 stats.exe，请手动填写路径", true);
      }
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "扫描失败", true);
    }
  };

  const handleSaveSpss = async () => {
    setSavingSpss(true);
    try {
      const saved = await apiClient.saveSettings(spssForm);
      onSaved(saved);
      notify("本机 SPSS 路径设置已保存至 .env");
      onClose();
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "保存失败", true);
    } finally {
      setSavingSpss(false);
    }
  };

  const tabMotionClass = hasSwitchedTab
    ? tabDirection === "right"
      ? "lg-tab-enter-right"
      : "lg-tab-enter-left"
    : "";
  const kindMotionClass = hasSwitchedKind
    ? kindDirection === "right"
      ? "lg-tab-enter-right"
      : "lg-tab-enter-left"
    : "";

  return (
    <div className="lg-modal-backdrop lg-modal-backdrop-top" onClick={onClose}>
      <div
        ref={sheetRef}
        role="dialog"
        aria-modal="true"
        aria-label="环境与 AI 模型设置"
        className="lg-modal-sheet"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Pinned Header: stays rock-steady while modal height morphs */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] px-6 pt-5 pb-3.5">
          <GlassTabs
            size="sm"
            aria-label="设置分类"
            value={activeTab}
            onValueChange={handleTabChange}
            options={[
              { value: "llm", label: "模型设置" },
              { value: "spss", label: "本地 SPSS 环境" },
            ]}
          />
          <div className="flex items-center gap-2">
            <div
              className={`lg-header-action-fade ${
                activeTab === "llm"
                  ? "opacity-100 translate-x-0"
                  : "pointer-events-none translate-x-2 opacity-0"
              }`}
              aria-hidden={activeTab !== "llm"}
            >
              <GlassButton
                size="sm"
                material="tinted"
                className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                icon={<FileText />}
                iconPosition="start"
                tabIndex={activeTab === "llm" ? 0 : -1}
                onClick={handleOpenConfig}
              >
                打开配置文件
              </GlassButton>
            </div>
            <GlassButton
              size="sm"
              material="clear"
              aria-label="关闭设置"
              icon={<X />}
              className="w-8 !px-0"
              onClick={onClose}
            />
          </div>
        </div>

        {/* Smooth Height-Morph Container */}
        <div
          className="lg-modal-morph"
          style={bodyHeight !== null ? { height: `${bodyHeight}px` } : undefined}
        >
          <div ref={bodyInnerRef} className="px-6 pt-4 pb-6">
            {activeTab === "llm" ? (
              <div key="llm" className={tabMotionClass}>
            <div className="mb-3">
              <div className="text-[16px] font-bold text-[var(--foreground)]">模型</div>
              <div className="mt-0.5 text-[12.5px] text-[var(--muted-foreground)]">
                填入各提供商的 API 密钥即可使用其模型，支持添加多个第三方或自定义模型接口。
              </div>
            </div>

            {/* 已配置模型提供商列表 */}
            <div className="mb-3.5 flex flex-col gap-2.5">
              {(registry?.providers || []).map((p) => {
                const isActive = registry?.active_provider_id === p.id;
                return (
                  <div
                    key={p.id}
                    className={`dsh-provider-row ${isActive ? "active" : ""}`}
                  >
                    <div
                      className="flex min-w-0 cursor-pointer items-center gap-2"
                      onClick={() => handleActivateProvider(p)}
                      title="点击设为当前使用模型"
                    >
                      <span className="truncate text-[14.5px] font-semibold text-[var(--foreground)]">
                        {p.name}
                      </span>
                      {p.kind === "custom" && (
                        <span className="rounded-md border border-[var(--border)] bg-[var(--surface-subtle)] px-1.5 py-0.5 text-[11px] text-[var(--muted-foreground)]">
                          自定义
                        </span>
                      )}
                      <span
                        className={`dsh-status-dot ${p.configured ? "ok" : "bad"}`}
                        title={p.configured ? "已配置可用" : "未配置密钥"}
                      />
                      {isActive && (
                        <span className="rounded-md bg-[var(--brand-soft)] px-2 py-0.5 text-[11px] font-semibold text-[var(--brand)]">
                          当前使用
                        </span>
                      )}
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <button
                        type="button"
                        className="lg-row-btn"
                        onClick={() => loadIntoForm(p)}
                      >
                        编辑
                      </button>
                      <button
                        type="button"
                        className="lg-row-btn lg-row-btn-danger"
                        onClick={() => handleDeleteProvider(p)}
                      >
                        删除
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>

            {!editorOpen ? (
              <button
                type="button"
                className="dsh-add-dashed-btn"
                onClick={() => openNewForm(catalog)}
              >
                <Plus className="size-4" /> 添加模型提供商
              </button>
            ) : (
              <div className="lg-panel-subtle lg-soft-reveal flex flex-col gap-3">
                <div>
                  <GlassTabs
                    size="sm"
                    aria-label="提供商类型"
                    value={kind}
                    onValueChange={handleSwitchKind}
                    options={[
                      { value: "builtin", label: "第三方模型提供商" },
                      { value: "custom", label: "自定义模型 API" },
                    ]}
                  />
                </div>

                {kind === "builtin" ? (
                  <div key="builtin" className={`flex flex-col gap-3 ${kindMotionClass}`}>
                    <div className="text-[12.5px] text-[var(--muted-foreground)]">
                      从内置目录中选择 DeepSeek、OpenAI、Kimi、通义千问等提供商，填入其 API 密钥即可使用。
                    </div>
                    <div>
                      <label className="field-label">提供商</label>
                      <select
                        className="lg-select"
                        value={providerType}
                        onChange={(e) => {
                          const key = e.target.value;
                          setProviderType(key);
                          const meta = catalog.find((c) => c.key === key);
                          if (meta) setDefaultModel(meta.default_model);
                          setFetchedModels([]);
                        }}
                      >
                        {catalog.map((c) => (
                          <option key={c.key} value={c.key}>
                            {c.name}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <label className="field-label">API 密钥</label>
                      <input
                        className="lg-input"
                        type="password"
                        value={apiKey}
                        placeholder={
                          selectedBuiltin
                            ? `留空使用环境认证 (${selectedBuiltin.env_var})`
                            : "填写 API 密钥"
                        }
                        onChange={(e) => setApiKey(e.target.value)}
                      />
                      {selectedBuiltin && (
                        editingExisting?.env_detected ? (
                          <div className="mt-1 text-[12.5px] text-[var(--success)]">
                            已检测到环境变量 {selectedBuiltin.env_var}，留空即可直接使用。
                          </div>
                        ) : !apiKey.trim() && providerType !== "ollama" ? (
                          <div className="mt-1 text-[12.5px] text-[var(--warning)]">
                            未检测到环境变量。请填写 API 密钥，或设置环境变量 {selectedBuiltin.env_var}。
                          </div>
                        ) : null
                      )}
                    </div>
                  </div>
                ) : (
                  <div key="custom" className={`flex flex-col gap-3 ${kindMotionClass}`}>
                    <div className="text-[12.5px] text-[var(--muted-foreground)]">
                      接入任意兼容 OpenAI 协议的自建或第三方中转接口（如 OneAPI、vLLM、内部代理等）。
                    </div>
                    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                      <div>
                        <label className="field-label">显示名称</label>
                        <input
                          className="lg-input"
                          value={customName}
                          placeholder="例如：qwen-stu / OpenCode"
                          onChange={(e) => setCustomName(e.target.value)}
                        />
                      </div>
                      <div>
                        <label className="field-label">默认模型 ID</label>
                        <input
                          className="lg-input"
                          value={defaultModel}
                          placeholder="留空或填写模型 ID，如 qwen-plus"
                          onChange={(e) => setDefaultModel(e.target.value)}
                        />
                      </div>
                    </div>
                    <div>
                      <label className="field-label">API 密钥</label>
                      <input
                        className="lg-input"
                        type="password"
                        value={apiKey}
                        placeholder="sk-..."
                        onChange={(e) => setApiKey(e.target.value)}
                      />
                    </div>
                  </div>
                )}

                <hr className="my-1 border-0 border-t border-[var(--border)]" />

                <button
                  type="button"
                  className="inline-flex cursor-pointer items-center gap-1.5 self-start border-0 bg-transparent px-0 py-0.5 text-[13px] font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  onClick={() => setShowAdvanced((s) => !s)}
                >
                  {showAdvanced ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
                  <span>自定义设置</span>
                </button>

                {(showAdvanced || kind === "custom") && (
                  <div className="flex flex-col gap-3">
                    <div>
                      <label className="field-label">API 地址</label>
                      <input
                        className="lg-input"
                        value={baseUrl}
                        placeholder={
                          kind === "builtin"
                            ? selectedBuiltin?.default_base_url || "由提供商配置默认地址"
                            : "https://api.example.com/v1"
                        }
                        onChange={(e) => setBaseUrl(e.target.value)}
                      />
                      {kind === "builtin" && selectedBuiltin && (
                        <div className="mt-1 text-[12px] text-[var(--muted-foreground)]">
                          默认地址：{selectedBuiltin.default_base_url}
                        </div>
                      )}
                    </div>

                    <div>
                      <label className="field-label">重试策略</label>
                      <select
                        className="lg-select max-w-[260px]"
                        value={retryPolicy}
                        onChange={(e) =>
                          setRetryPolicy(e.target.value as "default" | "aggressive" | "none")
                        }
                      >
                        <option value="default">默认（仅临时错误）</option>
                        <option value="aggressive">积极重试（最多 4 次）</option>
                        <option value="none">不重试</option>
                      </select>
                    </div>

                    <hr className="my-1 border-0 border-t border-[var(--border)]" />

                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <div className="text-[13.5px] font-semibold">模型目录</div>
                        <div className="text-[12px] text-[var(--muted-foreground)]">
                          {models.length === 0
                            ? kind === "builtin"
                              ? `正在使用适配器默认模型（${defaultModel || selectedBuiltin?.default_model || "gpt-4o-mini"}）`
                              : "尚未添加模型（可点击右侧获取或手动添加）"
                            : `已配置 ${models.length} 个模型（当前默认：${defaultModel || models[0]}）`}
                        </div>
                      </div>
                      <GlassButton
                        size="sm"
                        material="tinted"
                        className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                        disabled={fetchingModels}
                        onClick={handleFetchModels}
                      >
                        {fetchingModels ? "获取中..." : "获取可用模型"}
                      </GlassButton>
                    </div>

                    <div className="rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--surface)] p-3 text-[12.5px] text-[var(--muted-foreground)]">
                      {models.length === 0 ? (
                        <div>模型选择器中将不显示任何模型；目录外 ID 仍可直接发送。</div>
                      ) : (
                        <div className="flex flex-wrap gap-2">
                          {models.map((m) => (
                            <div
                              key={m}
                              className={`dsh-chip ${defaultModel === m ? "selected" : ""}`}
                            >
                              <span
                                className="cursor-pointer"
                                onClick={() => setDefaultModel(m)}
                                title="点击设为默认模型"
                              >
                                {m}
                              </span>
                              <X
                                className="size-3 cursor-pointer opacity-60 hover:opacity-100"
                                onClick={() => setModels(models.filter((x) => x !== m))}
                              />
                            </div>
                          ))}
                        </div>
                      )}

                      {fetchedModels.length > 0 && (
                        <div className="mt-2.5 border-t border-dashed border-[var(--border)] pt-2.5">
                          <div className="mb-1.5 font-semibold text-[var(--foreground)]">
                            远程可用模型（点击勾选加入目录）：
                          </div>
                          <div className="flex max-h-[110px] flex-wrap gap-2 overflow-y-auto">
                            {fetchedModels.map((fid) => (
                              <label key={fid} className="dsh-chip cursor-pointer">
                                <input
                                  type="checkbox"
                                  checked={models.includes(fid)}
                                  onChange={() => toggleFetchedModel(fid)}
                                />
                                <span>{fid}</span>
                              </label>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>

                    {addingModel ? (
                      <div className="flex items-center gap-2">
                        <input
                          className="lg-input flex-1"
                          value={newModelInput}
                          placeholder="输入模型 ID"
                          onChange={(e) => setNewModelInput(e.target.value)}
                          onKeyDown={(e) => e.key === "Enter" && handleAddManualModel()}
                        />
                        <GlassButton
                          size="sm"
                          material="tinted"
                          className="bg-[#0a6cff] text-white"
                          onClick={handleAddManualModel}
                        >
                          确定
                        </GlassButton>
                        <GlassButton
                          size="sm"
                          material="tinted"
                          className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                          onClick={() => setAddingModel(false)}
                        >
                          取消
                        </GlassButton>
                      </div>
                    ) : (
                      <div>
                        <GlassButton
                          size="sm"
                          material="tinted"
                          className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                          icon={<Plus />}
                          iconPosition="start"
                          onClick={() => setAddingModel(true)}
                        >
                          添加模型
                        </GlassButton>
                      </div>
                    )}
                  </div>
                )}

                <div className="mt-2 flex justify-end gap-3">
                  <GlassButton
                    size="sm"
                    material="tinted"
                    className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                    onClick={() => {
                      setEditorOpen(false);
                      setEditingId(null);
                    }}
                  >
                    取消
                  </GlassButton>
                  <GlassButton
                    size="sm"
                    material="tinted"
                    className="bg-[#0a6cff] text-white"
                    disabled={savingLlm}
                    onClick={handleSaveLlm}
                  >
                    {savingLlm ? "保存中..." : "保存"}
                  </GlassButton>
                </div>
              </div>
            )}
              </div>
            ) : (
              <div key="spss" className={tabMotionClass}>
                <div className="lg-panel-subtle flex flex-col gap-3.5">
                  <div>
                    <label className="field-label">本机 SPSS 主程序路径 (stats.exe / spssb.exe)</label>
                    <div className="flex items-center gap-2.5">
                      <input
                        className="lg-input flex-1"
                        value={spssForm.spss_executable_path}
                        placeholder="例如：C:\Program Files\IBM\SPSS Statistics\stats.exe"
                        onChange={(e) =>
                          setSpssForm({ ...spssForm, spss_executable_path: e.target.value })
                        }
                      />
                      <GlassButton
                        size="sm"
                        material="tinted"
                        className="shrink-0 bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                        icon={<Search />}
                        iconPosition="start"
                        onClick={handleScanSpss}
                      >
                        自动扫描
                      </GlassButton>
                    </div>
                  </div>

                  <div>
                    <label className="field-label">Hayes PROCESS 宏文件路径（可选 .sps）</label>
                    <input
                      className="lg-input"
                      value={spssForm.process_macro_path}
                      placeholder="例如：C:\SPSS\PROCESS\process.sps"
                      onChange={(e) =>
                        setSpssForm({ ...spssForm, process_macro_path: e.target.value })
                      }
                    />
                  </div>

                  <div className="mt-2 flex justify-end gap-3">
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
                      disabled={savingSpss}
                      onClick={handleSaveSpss}
                    >
                      {savingSpss ? "保存中..." : "保存 SPSS 设置"}
                    </GlassButton>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
