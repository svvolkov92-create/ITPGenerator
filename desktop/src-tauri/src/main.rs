// ИТП-Конструктор: окно программы и связь с модулем схемы (itp-engine.exe, Python).
// Модуль запускается один раз и живёт, пока открыто окно. Обмен — строками JSON через stdin/stdout,
// без сети. Если модуль упал, следующий запрос перезапускает его.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::Mutex;

use tauri::Manager;

struct Engine {
    child: Child,
    stdin: ChildStdin,
    stdout: BufReader<ChildStdout>,
}

impl Drop for Engine {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

struct EngineState(Mutex<Option<Engine>>);

/// Модуль схемы — в папке engine рядом с программой: так его кладёт установщик (bundle.resources).
fn engine_path() -> Result<PathBuf, String> {
    let exe = std::env::current_exe().map_err(|e| format!("не найден путь программы: {e}"))?;
    let dir = exe.parent().ok_or("не найдена папка программы")?;
    let name = if cfg!(windows) { "itp-engine.exe" } else { "itp-engine" };
    Ok(dir.join("engine").join(name))
}

fn spawn() -> Result<Engine, String> {
    let path = engine_path()?;
    let mut cmd = Command::new(&path);
    cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000; // без чёрного окна консоли
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    let mut child = cmd
        .spawn()
        .map_err(|e| format!("не удалось запустить модуль схемы {}: {e}", path.display()))?;
    let stdin = child.stdin.take().ok_or("нет канала ввода модуля схемы")?;
    let stdout = BufReader::new(child.stdout.take().ok_or("нет канала вывода модуля схемы")?);
    Ok(Engine { child, stdin, stdout })
}

fn roundtrip(engine: &mut Engine, req: &str) -> Result<String, String> {
    engine
        .stdin
        .write_all(req.as_bytes())
        .and_then(|_| engine.stdin.write_all(b"\n"))
        .and_then(|_| engine.stdin.flush())
        .map_err(|e| format!("модуль схемы не принимает запрос: {e}"))?;
    let mut line = String::new();
    let n = engine
        .stdout
        .read_line(&mut line)
        .map_err(|e| format!("модуль схемы не ответил: {e}"))?;
    if n == 0 {
        return Err("модуль схемы завершился".into());
    }
    Ok(line)
}

fn request(state: &EngineState, req: &str) -> Result<String, String> {
    let mut guard = state.0.lock().map_err(|_| "модуль схемы занят после сбоя".to_string())?;
    for attempt in 0..2 {
        if guard.is_none() {
            *guard = Some(spawn()?);
        }
        let engine = guard.as_mut().expect("модуль запущен");
        match roundtrip(engine, req) {
            Ok(line) => return Ok(line),
            Err(e) if attempt == 0 => {
                *guard = None; // перезапуск при следующей попытке
                let _ = e;
            }
            Err(e) => return Err(e),
        }
    }
    Err("модуль схемы недоступен".into())
}

/// Запрос к модулю схемы. Блокирующий обмен идёт в отдельном потоке, окно не подвисает.
#[tauri::command]
async fn engine(app: tauri::AppHandle, req: String) -> Result<String, String> {
    if req.contains('\n') {
        return Err("запрос должен быть одной строкой".into());
    }
    tauri::async_runtime::spawn_blocking(move || {
        let state = app.state::<EngineState>();
        request(&state, &req)
    })
    .await
    .map_err(|e| format!("сбой потока: {e}"))?
}

/// Открыть готовый документ программой по умолчанию. Только файлы, которые создаёт сама программа.
#[tauri::command]
fn open_file(path: String) -> Result<(), String> {
    const KINDS: [&str; 5] = ["docx", "xlsx", "dxf", "itp", "txt"];
    let file = std::path::Path::new(&path);
    let kind = file.extension().and_then(|x| x.to_str()).unwrap_or("").to_lowercase();
    if !KINDS.contains(&kind.as_str()) {
        return Err("такие файлы программа не открывает".into());
    }
    if !file.is_file() {
        return Err("файла уже нет на этом месте".into());
    }
    tauri_plugin_opener::open_path(&path, None::<&str>).map_err(|e| e.to_string())
}

/// Открыть ссылку на документ изготовителя в браузере. Только адреса сайтов: файлы и программы по ссылке не запускаются.
#[tauri::command]
fn open_url(url: String) -> Result<(), String> {
    let web = url.starts_with("https://") || url.starts_with("http://");
    if !web || url.chars().any(|c| c.is_control()) {
        return Err("ссылка должна начинаться с https:// или http://".into());
    }
    tauri_plugin_opener::open_url(&url, None::<&str>).map_err(|e| e.to_string())
}

/// Закрыть программу: после запуска установщика новой версии (Drop закрывает модуль схемы).
#[tauri::command]
fn quit(app: tauri::AppHandle) {
    app.exit(0);
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .manage(EngineState(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![engine, open_file, open_url, quit])
        .build(tauri::generate_context!())
        .expect("не удалось запустить ИТП-Конструктор")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                if let Ok(mut guard) = app.state::<EngineState>().0.lock() {
                    guard.take(); // Drop закрывает модуль схемы
                }
            }
        });
}
