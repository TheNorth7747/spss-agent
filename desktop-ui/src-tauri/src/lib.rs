use std::net::{TcpListener, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command};
use std::sync::Mutex;
use std::time::{Duration, Instant};

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

use tauri::{Manager, RunEvent, State};

#[cfg(target_os = "windows")]
const CREATE_NO_WINDOW: u32 = 0x08000000;

struct BackendState {
    base_url: String,
    child: Mutex<Option<Child>>,
}

#[tauri::command]
fn get_backend_url(state: State<BackendState>) -> String {
    state.base_url.clone()
}

#[tauri::command]
fn open_in_explorer(path: String) -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        Command::new("explorer")
            .arg(&path)
            .spawn()
            .map_err(|e| format!("无法打开路径 {path}: {e}"))?;
        return Ok(());
    }
    #[cfg(not(target_os = "windows"))]
    {
        Err(format!("当前平台暂不支持打开路径: {path}"))
    }
}

#[tauri::command]
fn window_start_dragging(window: tauri::Window) {
    let _ = window.start_dragging();
}

#[tauri::command]
fn window_minimize(window: tauri::Window) {
    let _ = window.minimize();
}

#[tauri::command]
fn window_toggle_maximize(window: tauri::Window) -> bool {
    let maximized = window.is_maximized().unwrap_or(false);
    if maximized {
        let _ = window.unmaximize();
    } else {
        let _ = window.maximize();
    }
    window.is_maximized().unwrap_or(!maximized)
}

#[tauri::command]
fn window_is_maximized(window: tauri::Window) -> bool {
    window.is_maximized().unwrap_or(false)
}

#[tauri::command]
fn window_close(window: tauri::Window) {
    let _ = window.close();
}

fn find_free_port() -> u16 {
    TcpListener::bind("127.0.0.1:0")
        .map(|l| l.local_addr().map(|a| a.port()).unwrap_or(18765))
        .unwrap_or(18765)
}

fn wait_for_port(port: u16, timeout: Duration) {
    let start = Instant::now();
    let addr = format!("127.0.0.1:{port}");
    while start.elapsed() < timeout {
        if TcpStream::connect(&addr).is_ok() {
            return;
        }
        std::thread::sleep(Duration::from_millis(120));
    }
}

fn spawn_python_backend(port: u16) -> Option<Child> {
    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.to_path_buf()));

    // 1. 优先查找同目录 engine\spss-agent-engine.exe（--onedir 秒开模式）或单文件 spss-agent-engine.exe
    if let Some(dir) = &exe_dir {
        for cand in [
            dir.join("engine").join("spss-agent-engine.exe"),
            dir.join("spss-agent-engine.exe"),
            dir.join("binaries").join("spss-agent-engine.exe"),
        ] {
            if cand.exists() {
                let mut cmd = Command::new(&cand);
                cmd.current_dir(dir)
                    .env("SPSS_AGENT_APP_DIR", dir)
                    .args(["--host", "127.0.0.1", "--port", &port.to_string()]);
                #[cfg(target_os = "windows")]
                cmd.creation_flags(CREATE_NO_WINDOW);
                if let Ok(child) = cmd.spawn() {
                    return Some(child);
                }
            }
        }
    }

    // 2. 开发模式：查找项目根目录下的 .venv\Scripts\python.exe
    let cwd = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
    let mut project_root = cwd.clone();
    for ancestor in cwd.ancestors() {
        if ancestor.join("src").join("api").join("server.py").exists() {
            project_root = ancestor.to_path_buf();
            break;
        }
    }

    let venv_py = project_root.join(".venv").join("Scripts").join("python.exe");
    let python_cmd = if venv_py.exists() {
        venv_py
    } else {
        PathBuf::from("python")
    };

    let mut cmd = Command::new(python_cmd);
    cmd.current_dir(&project_root).args([
        "-m",
        "src.api.server",
        "--host",
        "127.0.0.1",
        "--port",
        &port.to_string(),
    ]);
    #[cfg(target_os = "windows")]
    cmd.creation_flags(CREATE_NO_WINDOW);
    cmd.spawn().ok()
}

pub fn run() {
    let port = find_free_port();
    let child = spawn_python_backend(port);
    if child.is_some() {
        wait_for_port(port, Duration::from_secs(45));
    }

    let backend_state = BackendState {
        base_url: format!("http://127.0.0.1:{port}"),
        child: Mutex::new(child),
    };

    let app = tauri::Builder::default()
        .manage(backend_state)
        .invoke_handler(tauri::generate_handler![
            get_backend_url,
            open_in_explorer,
            window_start_dragging,
            window_minimize,
            window_toggle_maximize,
            window_is_maximized,
            window_close
        ])
        .build(tauri::generate_context!())
        .expect("构建 Tauri 应用失败");

    app.run(|app_handle, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = app_handle.try_state::<BackendState>() {
                if let Ok(mut guard) = state.child.lock() {
                    if let Some(mut child) = guard.take() {
                        let _ = child.kill();
                    }
                }
            }
        }
    });
}
