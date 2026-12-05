import React, { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, FileText, Plus, Search, X } from "lucide-react";
import { apiClient } from "../api/client";
import type {
  AppSettings,
  BuiltinProviderMeta,
  LLMProvidersPayload,
  LLMProviderView,
} from "../api/types";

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

  // ------------------------------------------------------------------
  // 1. DSH 风格模型设置状态（默认仅展示列表 + 虚线添加按钮，点击后展开编辑面板）
  // ------------------------------------------------------------------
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

  // ------------------------------------------------------------------
  // 2. 本地 SPSS 环境状态
  // ------------------------------------------------------------------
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
    if (!open) return;
    setActiveTab(initialTab);
    setEditorOpen(false);
    apiClient
      .getLlmProviders()
      .then((res) => setRegistry(res))
      .catch((e) => notify(e.message, true));

    apiClient
      .getSettings()
      .then(setSpssForm)
      .catch((e) => notify(e.message, true));
  }, [open, initialTab]);

  if (!open) return null;

  const catalog = registry?.builtin_catalog || [];
  const selectedBuiltin = catalog.find((c) => c.key === providerType);
  const editingExisting = registry?.providers.find((p) => p.id === editingId);

  const handleSwitchKind = (nextKind: "builtin" | "custom") => {
    setKind(nextKind);
    setFetchedModels([]);
    if (!editingId) {
      if (nextKind === "custom") {
        // 自定义模型 API：默认模型 ID 必须留空，不预填 deepseek-chat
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

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="dsh-modal" onClick={(e) => e.stopPropagation()}>
        <div className="dsh-header">
          <div className="dsh-segmented">
            <button
              className={`dsh-seg-btn ${activeTab === "llm" ? "active" : ""}`}
              onClick={() => setActiveTab("llm")}
            >
              模型设置
            </button>
            <button
              className={`dsh-seg-btn ${activeTab === "spss" ? "active" : ""}`}
              onClick={() => setActiveTab("spss")}
            >
              本地 SPSS 环境
            </button>
          </div>
          <div className="dsh-top-actions">
            {activeTab === "llm" && (
              <button className="dsh-outline-btn" onClick={handleOpenConfig}>
                <FileText size={14} /> 打开配置文件
              </button>
            )}
            <button className="dsh-icon-close" onClick={onClose} title="关闭">
              <X size={18} />
            </button>
          </div>
        </div>

        {activeTab === "llm" ? (
          <>
            <div style={{ marginBottom: 12 }}>
              <div style={{ fontSize: 16, fontWeight: 700, color: "#111827" }}>模型</div>
              <div className="dsh-hint-muted" style={{ marginTop: 2 }}>
                填入各提供商的 API 密钥即可使用其模型，支持添加多个第三方或自定义模型接口。
              </div>
            </div>

            {/* 1. 已配置模型提供商列表（每行均支持编辑与删除） */}
            <div className="dsh-provider-list">
              {(registry?.providers || []).map((p) => {
                const isActive = registry?.active_provider_id === p.id;
                return (
                  <div
                    key={p.id}
                    className={`dsh-provider-row ${isActive ? "active" : ""}`}
                  >
                    <div
                      className="dsh-provider-left"
                      onClick={() => handleActivateProvider(p)}
                      title="点击设为当前使用模型"
                    >
                      <span className="dsh-provider-name">{p.name}</span>
                      {p.kind === "custom" && (
                        <span className="dsh-custom-badge">自定义</span>
                      )}
                      <span
                        className={`dsh-status-dot ${p.configured ? "ok" : "bad"}`}
                        title={p.configured ? "已配置可用" : "未配置密钥"}
                      />
                      {isActive && <span className="dsh-active-badge">当前使用</span>}
                    </div>
                    <div className="dsh-provider-actions">
                      <button
                        className="dsh-outline-btn"
                        onClick={() => loadIntoForm(p)}
                      >
                        编辑
                      </button>
                      <button
                        className="dsh-delete-link"
                        onClick={() => handleDeleteProvider(p)}
                      >
                        删除
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* 2. 折叠态：虚线"+ 添加模型提供商"按钮；展开态：编辑/新建面板 */}
            {!editorOpen ? (
              <button
                className="dsh-add-dashed-btn"
                onClick={() => openNewForm(catalog)}
              >
                <Plus size={15} /> 添加模型提供商
              </button>
            ) : (
              <div className="dsh-editor-card">
                <div className="dsh-segmented">
                  <button
                    className={`dsh-seg-btn ${kind === "builtin" ? "active" : ""}`}
                    onClick={() => handleSwitchKind("builtin")}
                  >
                    第三方模型提供商
                  </button>
                  <button
                    className={`dsh-seg-btn ${kind === "custom" ? "active" : ""}`}
                    onClick={() => handleSwitchKind("custom")}
                  >
                    自定义模型 API
                  </button>
                </div>

                {kind === "builtin" ? (
                  <>
                    <div className="dsh-hint-muted">
                      从内置目录中选择 DeepSeek、OpenAI、Kimi、通义千问等提供商，填入其 API 密钥即可使用。
                    </div>
                    <div>
                      <label className="field-label">提供商</label>
                      <select
                        className="dsh-input"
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
                        className="dsh-input"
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
                          <div className="dsh-hint-ok">
                            已检测到环境变量 {selectedBuiltin.env_var}，留空即可直接使用。
                          </div>
                        ) : !apiKey.trim() && providerType !== "ollama" ? (
                          <div className="dsh-hint-warn">
                            未检测到环境变量。请填写 API 密钥，或设置环境变量 {selectedBuiltin.env_var}。
                          </div>
                        ) : null
                      )}
                    </div>
                  </>
                ) : (
                  <>
                    <div className="dsh-hint-muted">
                      接入任意兼容 OpenAI 协议的自建或第三方中转接口（如 OneAPI、vLLM、内部代理等）。
                    </div>
                    <div className="grid-2">
                      <div>
                        <label className="field-label">显示名称</label>
                        <input
                          className="dsh-input"
                          value={customName}
                          placeholder="例如：qwen-stu / OpenCode"
                          onChange={(e) => setCustomName(e.target.value)}
                        />
                      </div>
                      <div>
                        <label className="field-label">默认模型 ID</label>
                        <input
                          className="dsh-input"
                          value={defaultModel}
                          placeholder="留空或填写模型 ID，如 qwen-plus"
                          onChange={(e) => setDefaultModel(e.target.value)}
                        />
                      </div>
                    </div>
                    <div>
                      <label className="field-label">API 密钥</label>
                      <input
                        className="dsh-input"
                        type="password"
                        value={apiKey}
                        placeholder="sk-..."
                        onChange={(e) => setApiKey(e.target.value)}
                      />
                    </div>
                  </>
                )}

                <hr className="dsh-divider" />

                <button
                  className="dsh-accordion-btn"
                  onClick={() => setShowAdvanced((s) => !s)}
                >
                  {showAdvanced ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                  <span>自定义设置</span>
                </button>

                {(showAdvanced || kind === "custom") && (
                  <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                    <div>
                      <label className="field-label">API 地址</label>
                      <input
                        className="dsh-input"
                        value={baseUrl}
                        placeholder={
                          kind === "builtin"
                            ? selectedBuiltin?.default_base_url || "由提供商配置默认地址"
                            : "https://api.example.com/v1"
                        }
                        onChange={(e) => setBaseUrl(e.target.value)}
                      />
                      {kind === "builtin" && selectedBuiltin && (
                        <div className="dsh-hint-muted" style={{ marginTop: 4 }}>
                          默认地址：{selectedBuiltin.default_base_url}
                        </div>
                      )}
                    </div>

                    <div>
                      <label className="field-label">重试策略</label>
                      <select
                        className="dsh-input"
                        style={{ maxWidth: 260 }}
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

                    <hr className="dsh-divider" />

                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <div>
                        <div style={{ fontWeight: 600, fontSize: 13.5 }}>模型目录</div>
                        <div className="dsh-hint-muted">
                          {models.length === 0
                            ? kind === "builtin"
                              ? `正在使用适配器默认模型（${defaultModel || selectedBuiltin?.default_model || "gpt-4o-mini"}）`
                              : "尚未添加模型（可点击右侧获取或手动添加）"
                            : `已配置 ${models.length} 个模型（当前默认：${defaultModel || models[0]}）`}
                        </div>
                      </div>
                      <button
                        className="dsh-delete-link"
                        style={{ color: "#374151", fontWeight: 500 }}
                        onClick={handleFetchModels}
                        disabled={fetchingModels}
                      >
                        {fetchingModels ? "获取中..." : "获取可用模型"}
                      </button>
                    </div>

                    <div className="dsh-catalog-box">
                      {models.length === 0 ? (
                        <div>模型选择器中将不显示任何模型；目录外 ID 仍可直接发送。</div>
                      ) : (
                        <div className="dsh-model-chips">
                          {models.map((m) => (
                            <div
                              key={m}
                              className={`dsh-model-chip ${defaultModel === m ? "selected" : ""}`}
                            >
                              <span
                                style={{ cursor: "pointer" }}
                                onClick={() => setDefaultModel(m)}
                                title="点击设为默认模型"
                              >
                                {m}
                              </span>
                              <X
                                size={12}
                                style={{ cursor: "pointer", color: "#9ca3af" }}
                                onClick={() => setModels(models.filter((x) => x !== m))}
                              />
                            </div>
                          ))}
                        </div>
                      )}

                      {fetchedModels.length > 0 && (
                        <div style={{ marginTop: 10, paddingTop: 10, borderTop: "1px dashed #e5e7eb" }}>
                          <div style={{ marginBottom: 6, fontWeight: 600, color: "#374151" }}>
                            远程可用模型（点击勾选加入目录）：
                          </div>
                          <div className="dsh-model-chips" style={{ maxHeight: 110, overflowY: "auto" }}>
                            {fetchedModels.map((fid) => (
                              <label key={fid} className="dsh-model-chip" style={{ cursor: "pointer" }}>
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
                      <div style={{ display: "flex", gap: 8 }}>
                        <input
                          className="dsh-input"
                          value={newModelInput}
                          placeholder="输入模型 ID"
                          onChange={(e) => setNewModelInput(e.target.value)}
                          onKeyDown={(e) => e.key === "Enter" && handleAddManualModel()}
                        />
                        <button className="dsh-outline-btn" onClick={handleAddManualModel}>
                          确定
                        </button>
                        <button className="dsh-outline-btn" onClick={() => setAddingModel(false)}>
                          取消
                        </button>
                      </div>
                    ) : (
                      <div>
                        <button className="dsh-outline-btn" onClick={() => setAddingModel(true)}>
                          <Plus size={14} /> 添加模型
                        </button>
                      </div>
                    )}
                  </div>
                )}

                <div className="dsh-footer-actions">
                  <button
                    className="dsh-outline-btn"
                    onClick={() => {
                      setEditorOpen(false);
                      setEditingId(null);
                    }}
                  >
                    取消
                  </button>
                  <button
                    className="dsh-save-btn"
                    onClick={handleSaveLlm}
                    disabled={savingLlm}
                  >
                    {savingLlm ? "保存中..." : "保存"}
                  </button>
                </div>
              </div>
            )}
          </>
        ) : (
          <div className="dsh-editor-card">
            <div>
              <label className="field-label">本机 SPSS 主程序路径 (stats.exe / spssb.exe)</label>
              <div style={{ display: "flex", gap: 8 }}>
                <input
                  className="dsh-input"
                  value={spssForm.spss_executable_path}
                  placeholder="例如：C:\Program Files\IBM\SPSS Statistics\stats.exe"
                  onChange={(e) =>
                    setSpssForm({ ...spssForm, spss_executable_path: e.target.value })
                  }
                />
                <button className="dsh-outline-btn" onClick={handleScanSpss}>
                  <Search size={14} /> 自动扫描
                </button>
              </div>
            </div>

            <div>
              <label className="field-label">Hayes PROCESS 宏文件路径（可选 .sps）</label>
              <input
                className="dsh-input"
                value={spssForm.process_macro_path}
                placeholder="例如：C:\SPSS\PROCESS\process.sps"
                onChange={(e) =>
                  setSpssForm({ ...spssForm, process_macro_path: e.target.value })
                }
              />
            </div>

            <div className="dsh-footer-actions">
              <button className="dsh-outline-btn" onClick={onClose}>
                取消
              </button>
              <button
                className="dsh-save-btn"
                onClick={handleSaveSpss}
                disabled={savingSpss}
              >
                {savingSpss ? "保存中..." : "保存 SPSS 设置"}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
