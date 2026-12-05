import type { ScaleDimensionConfig, VariableMapping } from "../api/types";

export function formatVarLabel(
  varName: string,
  mappings: VariableMapping[] = [],
  dimensions: ScaleDimensionConfig[] = []
): string {
  if (!varName) return "";
  const dim = dimensions.find((d) => d.name === varName);
  if (dim) {
    const lbl = (dim.label || "").trim();
    return lbl && lbl !== dim.name ? `${lbl} (${dim.name})` : dim.name;
  }
  const m = mappings.find((item) => item.spss_name === varName);
  if (m) {
    const lbl = (m.label || m.original_name || "").trim();
    if (lbl && lbl !== m.spss_name) {
      const short = lbl.length > 22 ? `${lbl.slice(0, 22)}…` : lbl;
      return `${short} (${m.spss_name})`;
    }
  }
  return varName;
}

export function formatVarChineseOnly(
  varName: string,
  mappings: VariableMapping[] = [],
  dimensions: ScaleDimensionConfig[] = []
): string {
  if (!varName) return "";
  const dim = dimensions.find((d) => d.name === varName);
  if (dim) return (dim.label || dim.name).trim();
  const m = mappings.find((item) => item.spss_name === varName);
  if (m) return (m.label || m.original_name || m.spss_name).trim();
  return varName;
}

export function formatSigStars(p?: number | null): string {
  if (p == null) return "";
  if (p < 0.001) return "***";
  if (p < 0.01) return "**";
  if (p < 0.05) return "*";
  return "";
}
