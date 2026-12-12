use serde::{Deserialize, Serialize};
use std::{
    net::{Ipv4Addr, SocketAddr, TcpStream},
    path::PathBuf,
    sync::{
        atomic::{AtomicUsize, Ordering},
        mpsc,
    },
    time::{Duration, Instant},
};
use tauri::{
    webview::{NewWindowResponse, PageLoadEvent, WebviewBuilder},
    Manager, PhysicalPosition, PhysicalSize, Url, Webview, WebviewUrl, WebviewWindowBuilder,
};

const BRIDGE: &str = "http://127.0.0.1:8001/api/studio-tutor/bridge";
const LOGIN: &str = "http://127.0.0.1:3782/login";
static CURRENT: AtomicUsize = AtomicUsize::new(0);

#[derive(Serialize, Deserialize)]
pub(crate) struct Reply {
    status: u16,
    #[serde(default)]
    answer: String,
}

fn listening(port: u16) -> bool {
    let endpoint = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
    TcpStream::connect_timeout(&endpoint, Duration::from_millis(700)).is_ok()
}

fn evaluate(view: &Webview, code: String) -> Result<String, String> {
    let (sender, receiver) = mpsc::channel();
    view.eval_with_callback(code, move |result| {
        let _ = sender.send(result);
    })
    .map_err(|_| "本机连接页不可用。")?;
    receiver
        .recv_timeout(Duration::from_secs(5))
        .map_err(|_| "本机连接页没有响应。".into())
}

fn current(request: usize) -> Result<(), String> {
    if CURRENT.load(Ordering::SeqCst) == request {
        Ok(())
    } else {
        Err("已离开本次提问。".into())
    }
}

fn ask(main: Webview, id: usize, excerpt: String, question: String) -> Result<Reply, String> {
    if !listening(8001) {
        return Err(
            "本机 DeepTutor 尚未连接。先打开 DeepTutor 并等它启动，或展开本地提示继续学。".into(),
        );
    }
    current(id)?;
    let (sender, ready) = mpsc::channel();
    let target = Url::parse(BRIDGE).unwrap();
    let builder = WebviewBuilder::new(format!("studio-tutor-{id}"), WebviewUrl::External(target))
        .data_directory(main.state::<PathBuf>().inner().clone())
        .focused(false)
        .on_navigation(|url| url.as_str() == BRIDGE)
        .on_new_window(|_, _| NewWindowResponse::Deny)
        .on_page_load(move |_, load| {
            if load.event() == PageLoadEvent::Finished && load.url().as_str() == BRIDGE {
                let _ = sender.send(());
            }
        });
    // The first-party view carries DeepTutor's HttpOnly session cookie; the classroom
    // never reads it. It makes exactly one POST for this explicit confirmation.
    let connection = main
        .window()
        .add_child(
            builder,
            PhysicalPosition::new(0, 0),
            PhysicalSize::new(1, 1),
        )
        .map_err(|_| "无法建立随课辅导连接。")?;
    let result = (|| {
        connection.hide().map_err(|_| "无法初始化随课辅导。")?;
        ready
            .recv_timeout(Duration::from_secs(9))
            .map_err(|_| "未连接到随课辅导扩展，请检查本机 DeepTutor。")?;
        current(id)?;
        let body = serde_json::json!({"excerpt": excerpt, "question": question});
        let code = format!(
            r#"(() => {{
          if (location.href !== '{BRIDGE}' || !document.querySelector('meta[name="studio-tutor-bridge"][content="1"]')) return false;
          window.__lessonReply = null;
          fetch('/api/studio-tutor/ask', {{method:'POST', credentials:'same-origin', redirect:'error',
            cache:'no-store', headers:{{'Content-Type':'application/json','X-Studio-Tutor':'lesson-v1'}},
            body:JSON.stringify({body})}})
            .then(async r => {{const data=r.ok ? await r.json() : {{}};
               window.__lessonReply={{status:r.status,answer: typeof data.answer === 'string' ? data.answer : ''}};}})
            .catch(() => {{window.__lessonReply={{status:503,answer:''}};}});
          return true;
        }})()"#
        );
        if evaluate(&connection, code)? != "true" {
            return Err(
                "本机 DeepTutor 未加载随课辅导扩展，请检查安装版本并重新打开 DeepTutor。".into(),
            );
        }
        let start = Instant::now();
        while start.elapsed() < Duration::from_secs(97) {
            current(id)?;
            let reply = evaluate(&connection, "window.__lessonReply || null".into())?;
            if reply != "null" && !reply.is_empty() {
                return serde_json::from_str(&reply).map_err(|_| "模型回答格式无法识别。".into());
            }
            std::thread::sleep(Duration::from_millis(250));
        }
        Err("本次回答超时，可以先看本地提示。".into())
    })();
    let _ = connection.close();
    result
}

#[tauri::command]
pub(crate) async fn lesson_tutor_ask(
    webview: Webview,
    excerpt: String,
    question: String,
) -> Result<Reply, String> {
    super::inline_reader::require_main(&webview)?;
    if excerpt.trim().is_empty()
        || question.trim().is_empty()
        || excerpt.chars().count() > 4000
        || question.chars().count() > 1500
    {
        return Err("请检查本节摘录与问题的长度。".into());
    }
    let id = CURRENT.fetch_add(1, Ordering::SeqCst) + 1;
    tauri::async_runtime::spawn_blocking(move || ask(webview, id, excerpt, question))
        .await
        .map_err(|_| "随课辅导连接已结束。")?
}

#[tauri::command]
pub(crate) fn lesson_tutor_cancel(webview: Webview) -> Result<(), String> {
    super::inline_reader::require_main(&webview)?;
    CURRENT.fetch_add(1, Ordering::SeqCst);
    Ok(())
}

#[tauri::command]
pub(crate) async fn lesson_tutor_login(webview: Webview) -> Result<(), String> {
    super::inline_reader::require_main(&webview)?;
    if !listening(3782) {
        return Err("请先打开本机 DeepTutor。".into());
    }
    let app = webview.app_handle();
    if let Some(window) = app.get_webview_window("studio-tutor-login") {
        return window.set_focus().map_err(|_| "无法显示登录窗口。".into());
    }
    WebviewWindowBuilder::new(
        app,
        "studio-tutor-login",
        WebviewUrl::External(Url::parse(LOGIN).unwrap()),
    )
    .title("登录 DeepTutor · 完成后关闭此窗口")
    .inner_size(640.0, 730.0)
    .data_directory(webview.state::<PathBuf>().inner().clone())
    .on_navigation(|url| {
        url.scheme() == "http" && url.host_str() == Some("127.0.0.1") && url.port() == Some(3782)
    })
    .on_new_window(|_, _| NewWindowResponse::Deny)
    .build()
    .map(|_| ())
    .map_err(|_| "无法打开 DeepTutor 官方登录页。".into())
}
