#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::sync::Mutex;
use tauri::{Manager, RunEvent};
use tauri_plugin_shell::{
    process::{CommandChild, CommandEvent},
    ShellExt,
};

const SERVICE: &str = "com.bima.clipper";
const PORT: &str = "8765";

struct Engine(Mutex<Option<CommandChild>>);

fn entry() -> Result<keyring::Entry, String> {
    keyring::Entry::new(SERVICE, "openai").map_err(|e| e.to_string())
}

#[tauri::command]
fn get_api_key() -> Option<String> {
    entry().ok()?.get_password().ok()
}

#[tauri::command]
fn set_api_key(key: String) -> Result<(), String> {
    let e = entry()?;
    let key = key.trim();
    if key.is_empty() {
        let _ = e.delete_credential();
        Ok(())
    } else {
        e.set_password(key).map_err(|e| e.to_string())
    }
}

fn spawn_engine(app: &tauri::AppHandle) -> Result<CommandChild, Box<dyn std::error::Error>> {
    let mut cmd = app
        .shell()
        .sidecar("clipper-engine")?
        // --parent-pid: engine mati sendiri kalau app ini mati (penting di Windows, lihat main.py)
        .args(["serve", "--port", PORT, "--watch-parent", "--parent-pid", &std::process::id().to_string()]);
    if let Some(k) = get_api_key() {
        cmd = cmd.env("OPENAI_API_KEY", k);
    }
    let (mut rx, child) = cmd.spawn()?;
    tauri::async_runtime::spawn(async move {
        while let Some(ev) = rx.recv().await {
            match ev {
                CommandEvent::Stdout(l) | CommandEvent::Stderr(l) => {
                    eprintln!("[engine] {}", String::from_utf8_lossy(&l).trim_end())
                }
                CommandEvent::Terminated(p) => eprintln!("[engine] exit code {:?}", p.code),
                _ => {}
            }
        }
    });
    Ok(child)
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(Engine(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![get_api_key, set_api_key])
        .setup(|app| {
            // Saat dev, jalankan engine Python manual & set CLIPPER_EXTERNAL_ENGINE=1
            if std::env::var("CLIPPER_EXTERNAL_ENGINE").is_err() {
                match spawn_engine(app.handle()) {
                    Ok(c) => *app.state::<Engine>().0.lock().unwrap() = Some(c),
                    Err(e) => eprintln!("gagal start engine: {e}"),
                }
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("gagal build app")
        .run(|app, ev| {
            if let RunEvent::Exit = ev {
                if let Some(c) = app.state::<Engine>().0.lock().unwrap().take() {
                    let _ = c.kill();
                }
            }
        });
}
