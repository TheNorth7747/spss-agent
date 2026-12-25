export interface VariableMapping {
  original_name: string;
  spss_name: string;
  label?: string | null;
  value_labels: Record<string, string>;
  measure: "nominal" | "ordinal" | "scale";
  role: "meta" | "demographic" | "item" | "score" | "attention";
}

export interface ScaleDimensionConfig {
  name: string;
  label?: string | null;
  items: string[];
  reverse_items: string[];
  min_val: number;
  max_val: number;
  aggregation: "mean" | "sum";
}

export interface AttentionCheckRule {
  column: string;
  expected_value: string | number;
}

export interface CleaningRuleConfig {
  duration_column?: string | null;
  min_duration_seconds?: number | null;
  min_duration_median_ratio?: number | null;
  straight_lining_columns?: string[];
  max_consecutive_same?: number | null;
  drop_zero_variance: boolean;
  attention_checks: AttentionCheckRule[];
  max_missing_ratio?: number | null;
  missing_imputation: "none" | "mean" | "median" | "mode";
  dimensions: ScaleDimensionConfig[];
  variable_mappings?: VariableMapping[];
}

export interface CleaningSummary {
  total_rows: number;
  valid_rows: number;
  removed_total: number;
  removed_by_reason: Record<string, number>;
  removed_row_indices: number[];
  reversed_items: string[];
  computed_dimensions: string[];
}

export interface ItemReliabilityStat {
  item: string;
  citc: number;
  alpha_if_deleted: number;
  suggest_delete: boolean;
}

export interface DimensionReliabilityReport {
  dimension: string;
  label?: string | null;
  n_items: number;
  n_valid: number;
  cronbach_alpha: number;
  items: ItemReliabilityStat[];
  recommendations: string[];
}

export interface ValidityReport {
  kmo: number;
  bartlett_chi2: number;
  bartlett_df: number;
  bartlett_p: number;
  n_items: number;
  n_valid: number;
}

export interface DistributionStat {
  variable: string;
  n_valid: number;
  mean: number;
  std: number;
  skewness: number;
  kurtosis: number;
  outlier_count_3sigma: number;
  outlier_count_iqr: number;
  min_val: number;
  max_val: number;
}

export interface DiagnosticsReport {
  reliability: DimensionReliabilityReport[];
  validity?: ValidityReport | null;
  distributions: DistributionStat[];
}

export interface AnalysisPipelineConfig {
  descriptives?: {
    categorical_vars: string[];
    continuous_vars: string[];
  } | null;
  differences: Array<{
    test_type: "independent_t" | "paired_t" | "oneway_anova" | "ancova";
    group_var?: string | null;
    group_values?: [number, number];
    dependent_vars: string[];
    paired_vars?: Array<[string, string]>;
    covariates: string[];
    posthoc?: string;
  }>;
  correlations: Array<{
    variables: string[];
    method: "pearson" | "spearman";
    two_tailed?: boolean;
  }>;
  regressions: Array<{
    dependent_var: string;
    blocks: string[][];
    include_vif: boolean;
    standardized?: boolean;
  }>;
  mediations: Array<{
    x: string;
    mediators: string[];
    y: string;
    covariates: string[];
    x_type: "continuous" | "binary" | "multicategorical";
    x_is_multicategorical: boolean;
    standardize_continuous: boolean;
    bootstrap_samples: number;
    model_number?: number;
    run_process?: boolean;
    confidence_level?: number;
  }>;
  include_spss_charts?: boolean;
}

export type ChartType =
  | "grouped_bar"
  | "bar"
  | "error_bar"
  | "line"
  | "boxplot"
  | "scatter"
  | "corr_heatmap";

export type ChartPalette = "academic_blue" | "grayscale" | "warm_academic" | "soft_morandi";
export type ChartAggregation = "mean" | "sum" | "count" | "median";

export interface ChartSpec {
  id: string;
  source: "auto" | "custom";
  chart_type: ChartType;
  title: string;
  x_var?: string | null;
  y_vars: string[];
  hue_var?: string | null;
  aggregation: ChartAggregation;
  palette: ChartPalette;
  show_values: boolean;
  show_error_bars: boolean;
  legend_position: "bottom" | "top_right" | "none";
  x_label: string;
  y_label: string;
  included_in_export: boolean;
  auto_bundle_ref?: string | null;
}

export interface MediationResult {
  model_number: number;
  x: string;
  y: string;
  mediators: string[];
  a: number;
  b: number;
  c: number;
  c_prime: number;
  c_prime_p?: number | null;
  indirect_effect: number;
  boot_se: number;
  boot_llci: number;
  boot_ulci: number;
  conclusion: "NOT_SIGNIFICANT" | "FULL_MEDIATION" | "PARTIAL_MEDIATION" | "SUPPRESSION_EFFECT";
  effect_ratio_pct?: number | null;
  suppression_ratio_pct?: number | null;
  conclusion_label_zh?: string | null;
  warning_note?: string | null;
}

export interface ParsedAnalysisBundle {
  descriptives?: {
    frequencies: Array<{ variable: string; total_n: number; rows: Array<{ category: string; count: number; percent: number }> }>;
    descriptives: Array<{ variable: string; n: number; min_val?: number; max_val?: number; mean: number; sd: number }>;
  } | null;
  differences: Array<{
    test_type: string;
    dependent_var: string;
    statistic_name: string;
    statistic: number;
    p_value: number;
    effect_size?: number | null;
    effect_size_name?: string | null;
  }>;
  correlations: Array<{
    method: string;
    variables: string[];
    cells: Array<{ var_x: string; var_y: string; r: number; p_value?: number | null }>;
  }>;
  regressions: Array<{
    model_index: number;
    dependent_var: string;
    r_squared: number;
    delta_r_squared?: number | null;
    f_value?: number | null;
  }>;
  mediations: MediationResult[];
}

export interface SPSSRunResult {
  mode: "auto" | "manual";
  success: boolean;
  run_dir: string;
  data_path: string;
  syntax_path: string;
  xml_path: string;
  process_txt_path?: string | null;
  outputs_ready: Record<string, boolean>;
  process_missing_warning: boolean;
  message: string;
}

export interface DualPerspectiveInterpretation {
  academic_text: string;
  plain_summary: string;
}

export interface AppSettings {
  spss_executable_path: string;
  spss_available: boolean;
  process_macro_path: string;
  llm_api_key: string;
  llm_base_url: string;
  llm_model: string;
  workspace_dir: string;
}

export interface BuiltinProviderMeta {
  key: string;
  name: string;
  default_base_url: string;
  env_var: string;
  default_model: string;
  suggested_models: string[];
}

export interface LLMProviderView {
  id: string;
  name: string;
  kind: "builtin" | "custom";
  provider_type?: string | null;
  api_key: string;
  base_url: string;
  retry_policy: "default" | "aggressive" | "none";
  models: string[];
  default_model: string;
  env_var?: string | null;
  configured: boolean;
  env_detected: boolean;
  effective_base_url: string;
  effective_model: string;
}

export interface LLMProvidersPayload {
  builtin_catalog: BuiltinProviderMeta[];
  providers: LLMProviderView[];
  active_provider_id?: string | null;
  active_model: string;
  config_file_path: string;
}

export interface SessionStateSnapshot {
  is_demo_mode: boolean;
  stale_steps: number[];
  dataset: {
    file_name: string;
    mappings: VariableMapping[];
    variable_labels: Record<string, string>;
    column_unique_values: Record<string, Array<string | number>>;
    preview: {
      columns: string[];
      rows: Array<Record<string, unknown>>;
      total_rows: number;
      total_cols: number;
    };
  } | null;
  dimensions: ScaleDimensionConfig[];
  available_columns: string[];
  cleaning_rules: CleaningRuleConfig | null;
  cleaning_summary: CleaningSummary | null;
  diagnostics: DiagnosticsReport | null;
  pipeline_config: AnalysisPipelineConfig | null;
  generated_syntax: string;
  oms_balanced: boolean;
  spss_run_result: SPSSRunResult | null;
  engine_mode?: "native" | "spss_auto" | "spss_manual" | "sample" | null;
  compute_elapsed_ms?: number | null;
  parsed_bundle: ParsedAnalysisBundle | null;
  interpretation: DualPerspectiveInterpretation | null;
  interpretation_unmatched: string[];
  last_export_dir: string | null;
  export_artifacts: Record<string, string>;
  charts: ChartSpec[];
}
