/**
 * Tauri v2 IPC 桥接层：
 * - 在 Tauri 桌面壳内运行时，向 Rust 后端查询动态分配的 Python FastAPI 端口；
 * - 在浏览器/Vite 开发模式下自动回退至同源或本地默认端口 18765。
 */

interface TauriInternals {
  invoke: <T = unknown>(cmd: string, args?: Record<string, unknown>) => Promise<T>;
}

declare global {
  interface Window {
    __TAURI_INTERNALS__?: TauriInternals;
  }
}

let cachedBaseUrl: string | null = null;
let backendReadyPromise: Promise<void> | null = null;

export function isTauriRuntime(): boolean {
  return typeof window !== "undefined" && Boolean(window.__TAURI_INTERNALS__?.invoke);
}

export async function getBackendBaseUrl(): Promise<string> {
  if (cachedBaseUrl !== null) {
    return cachedBaseUrl;
  }
  if (isTauriRuntime()) {
    try {
      const url = await window.__TAURI_INTERNALS__!.invoke<string>("get_backend_url");
      if (url) {
        cachedBaseUrl = url.replace(/\/+$/, "");
        return cachedBaseUrl;
      }
    } catch {
      // 回退默认地址
    }
  }
  if (typeof window !== "undefined" && window.location.protocol.startsWith("http")) {
    // Vite dev server 会代理 /api，FastAPI 静态托管时同源即可
    cachedBaseUrl = "";
    return cachedBaseUrl;
  }
  cachedBaseUrl = "http://127.0.0.1:18765";
  return cachedBaseUrl;
}

/**
 * 配合 Tauri 非阻塞秒开窗口：首请求前轻量等待本地引擎 /api/health 就绪（40ms 轮询，就绪后零开销）。
 */
export function ensureBackendReady(timeoutMs = 30000): Promise<void> {
  if (!backendReadyPromise) {
    backendReadyPromise = (async () => {
      const base = await getBackendBaseUrl();
      const deadline = Date.now() + timeoutMs;
      while (Date.now() < deadline) {
        try {
          const res = await fetch(`${base}/api/health`, { cache: "no-store" });
          if (res.ok) return;
        } catch {
          // 引擎仍在冷启动，短暂等待
        }
        await new Promise((r) => setTimeout(r, 40));
      }
    })();
  }
  return backendReadyPromise;
}

export async function openPathInSystem(targetPath: string): Promise<void> {
  if (isTauriRuntime()) {
    await window.__TAURI_INTERNALS__!.invoke("open_in_explorer", { path: targetPath });
    return;
  }
  const base = await getBackendBaseUrl();
  const res = await fetch(`${base}/api/system/open-path`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path: targetPath }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "打开路径失败" }));
    throw new Error(err.detail || "打开路径失败");
  }
}

export async function startWindowDragging(): Promise<void> {
  if (!isTauriRuntime()) return;
  try {
    await window.__TAURI_INTERNALS__!.invoke("window_start_dragging");
  } catch {
    // ignore outside desktop window
  }
}

export async function minimizeWindow(): Promise<void> {
  if (!isTauriRuntime()) return;
  try {
    await window.__TAURI_INTERNALS__!.invoke("window_minimize");
  } catch {
    // ignore
  }
}

export async function toggleMaximizeWindow(): Promise<boolean> {
  if (!isTauriRuntime()) return false;
  try {
    return await window.__TAURI_INTERNALS__!.invoke<boolean>("window_toggle_maximize");
  } catch {
    return false;
  }
}

export async function isWindowMaximized(): Promise<boolean> {
  if (!isTauriRuntime()) return false;
  try {
    return await window.__TAURI_INTERNALS__!.invoke<boolean>("window_is_maximized");
  } catch {
    return false;
  }
}

export async function closeWindow(): Promise<void> {
  if (!isTauriRuntime()) return;
  try {
    await window.__TAURI_INTERNALS__!.invoke("window_close");
  } catch {
    // ignore
  }
}
