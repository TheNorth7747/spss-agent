import { ensureBackendReady, getBackendBaseUrl } from "./tauriBridge";
import type {
  AnalysisPipelineConfig,
  AppSettings,
  ChartSpec,
  CleaningRuleConfig,
  LLMProvidersPayload,
  ScaleDimensionConfig,
  SessionStateSnapshot,
  VariableMapping,
} from "./types";

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  await ensureBackendReady();
  const base = await getBackendBaseUrl();
  const res = await fetch(`${base}${path}`, init);
  if (!res.ok) {
    let msg = `请求失败 (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) {
        msg = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}

export const apiClient = {
  getState: () => requestJson<SessionStateSnapshot>("/api/state"),
  resetSession: () => requestJson<SessionStateSnapshot>("/api/session/reset", { method: "POST" }),
  getSettings: () => requestJson<AppSettings>("/api/settings"),
  saveSettings: (payload: Partial<AppSettings>) =>
    requestJson<AppSettings>("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  scanSpss: () =>
    requestJson<{ found: string[] }>("/api/settings/scan-spss", { method: "POST" }),
  pickFolder: (payload?: { title?: string; initial_dir?: string }) =>
    requestJson<{ path: string | null; cancelled: boolean }>("/api/system/pick-folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    }),

  getLlmProviders: () => requestJson<LLMProvidersPayload>("/api/llm/providers"),
  upsertLlmProvider: (payload: {
    id?: string | null;
    name: string;
    kind: "builtin" | "custom";
    provider_type?: string | null;
    api_key: string;
    base_url: string;
    retry_policy: "default" | "aggressive" | "none";
    models: string[];
    default_model: string;
    env_var?: string | null;
    set_active?: boolean;
  }) =>
    requestJson<LLMProvidersPayload>("/api/llm/providers", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  deleteLlmProvider: (providerId: string) =>
    requestJson<LLMProvidersPayload>(`/api/llm/providers/${encodeURIComponent(providerId)}`, {
      method: "DELETE",
    }),
  setActiveLlm: (provider_id: string, model = "") =>
    requestJson<LLMProvidersPayload>("/api/llm/active", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider_id, model }),
    }),
  fetchLlmModels: (payload: {
    base_url: string;
    api_key: string;
    provider_type?: string | null;
    provider_id?: string | null;
  }) =>
    requestJson<{ models: string[] }>("/api/llm/fetch-models", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  openLlmConfigFile: () =>
    requestJson<{ path: string }>("/api/llm/open-config", { method: "POST" }),

  uploadSurvey: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return requestJson<SessionStateSnapshot>("/api/step1/upload", {
      method: "POST",
      body: form,
    });
  },
  loadDemoSurvey: () =>
    requestJson<SessionStateSnapshot>("/api/step1/load-demo", { method: "POST" }),
  saveDimensions: (dimensions: ScaleDimensionConfig[]) =>
    requestJson<SessionStateSnapshot>("/api/step1/dimensions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dimensions }),
    }),
  saveMappings: (mappings: VariableMapping[]) =>
    requestJson<SessionStateSnapshot>("/api/step1/mappings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mappings }),
    }),
  aiParseScale: (scale_description: string = "") =>
    requestJson<SessionStateSnapshot>("/api/step1/ai-parse-scale", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scale_description }),
    }),

  cleanAndDiagnose: (rules: CleaningRuleConfig) =>
    requestJson<SessionStateSnapshot>("/api/step2/clean-diagnose", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rules }),
    }),
  applyDeleteSuggestions: () =>
    requestJson<SessionStateSnapshot>("/api/step2/apply-delete-suggestions", {
      method: "POST",
    }),

  compilePipeline: (pipeline: AnalysisPipelineConfig) =>
    requestJson<SessionStateSnapshot>("/api/step3/compile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(pipeline),
    }),
  aiPlanAnalysis: (research_request: string) =>
    requestJson<SessionStateSnapshot>("/api/step3/ai-plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ research_request }),
    }),

  runNativeStats: () =>
    requestJson<SessionStateSnapshot>("/api/step4/run-native", { method: "POST" }),
  runSpssAuto: () =>
    requestJson<SessionStateSnapshot>("/api/step4/run-auto", { method: "POST" }),
  exportSpssBundle: () =>
    requestJson<SessionStateSnapshot>("/api/step4/export-bundle", { method: "POST" }),
  checkAndParseOutputs: () =>
    requestJson<SessionStateSnapshot>("/api/step4/check-and-parse", { method: "POST" }),
  uploadSpssOutputs: async (xmlFile: File, txtFile?: File | null) => {
    const form = new FormData();
    form.append("xml_file", xmlFile);
    if (txtFile) {
      form.append("txt_file", txtFile);
    }
    return requestJson<SessionStateSnapshot>("/api/step4/upload-outputs", {
      method: "POST",
      body: form,
    });
  },
  loadSampleOutputs: () =>
    requestJson<SessionStateSnapshot>("/api/step4/load-sample-outputs", { method: "POST" }),

  getPlotUrl: async (index = 0) => {
    await ensureBackendReady();
    const base = await getBackendBaseUrl();
    return `${base}/api/step5/plot/${index}?t=${Date.now()}`;
  },
  getPlotSvgUrl: async (index = 0) => {
    await ensureBackendReady();
    const base = await getBackendBaseUrl();
    return `${base}/api/step5/plot/${index}/svg?t=${Date.now()}`;
  },
  getChartImageUrl: async (chartId: string) => {
    await ensureBackendReady();
    const base = await getBackendBaseUrl();
    return `${base}/api/step5/charts/${encodeURIComponent(chartId)}/image?t=${Date.now()}`;
  },
  getChartSvgUrl: async (chartId: string) => {
    await ensureBackendReady();
    const base = await getBackendBaseUrl();
    return `${base}/api/step5/charts/${encodeURIComponent(chartId)}/svg?t=${Date.now()}`;
  },
  createCustomChart: (spec: Partial<ChartSpec> & { chart_type: ChartSpec["chart_type"] }) =>
    requestJson<SessionStateSnapshot>("/api/step5/charts/custom", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(spec),
    }),
  updateChart: (chartId: string, patch: Partial<ChartSpec>) =>
    requestJson<SessionStateSnapshot>(`/api/step5/charts/${encodeURIComponent(chartId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),
  deleteChart: (chartId: string) =>
    requestJson<SessionStateSnapshot>(`/api/step5/charts/${encodeURIComponent(chartId)}`, {
      method: "DELETE",
    }),
  aiInterpret: () =>
    requestJson<SessionStateSnapshot>("/api/step5/ai-interpret", { method: "POST" }),
  exportAll: (target_dir?: string) =>
    requestJson<SessionStateSnapshot>("/api/step5/export-all", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target_dir: target_dir || null }),
    }),
  getDownloadUrl: async (kind: "docx" | "zip" | "png" | "svg") => {
    const base = await getBackendBaseUrl();
    return `${base}/api/step5/download/${kind}`;
  },
};
