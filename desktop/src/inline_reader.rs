use std::{
    net::{IpAddr, Ipv4Addr},
    path::PathBuf,
    sync::{mpsc, Arc, Mutex, MutexGuard},
    time::Duration,
};

use serde::{Deserialize, Serialize};
use tauri::{
    webview::{NewWindowResponse, WebviewBuilder},
    Manager, PhysicalPosition, PhysicalSize, Rect, Url, Webview, WebviewUrl,
};
use webview2_com::{
    Microsoft::Web::WebView2::Win32::{
        ICoreWebView2, COREWEBVIEW2_WEB_ERROR_STATUS_HOST_NAME_NOT_RESOLVED,
        COREWEBVIEW2_WEB_ERROR_STATUS_OPERATION_CANCELED, COREWEBVIEW2_WEB_ERROR_STATUS_TIMEOUT,
    },
    NavigationCompletedEventHandler,
};

type Result<T> = std::result::Result<T, String>;

#[derive(Default, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct ReaderStatus {
    url: String,
    loading: bool,
    can_back: bool,
    can_forward: bool,
    error: String,
    media: Option<MediaPosition>,
}

#[derive(Clone, Deserialize, Serialize)]
struct MediaPosition {
    key: String,
    seconds: u32,
}

// Query a public player's time only. Keep third-party page content out of the study record.
fn read_position(
    view: &Webview,
    url: &Url,
    key: &str,
    resume: Option<u32>,
) -> Option<MediaPosition> {
    let host = url.host_str()?;
    if !(matches!(host, "www.youtube.com" | "m.youtube.com" | "youtube.com")
        && url.path() == "/watch"
        || matches!(host, "www.bilibili.com" | "bilibili.com") && url.path().starts_with("/video/")
        || host == "player.bilibili.com" && url.path() == "/player.html")
    {
        return None;
    }
    let expected = serde_json::to_string(key).ok()?;
    let seek = serde_json::to_string(&resume.filter(|t| *t <= 604800)).ok()?;
    let script = format!(
        r#"(() => {{
      const u=new URL(location.href), yt=u.hostname.endsWith('youtube.com');
      const player=document.getElementById('movie_player');
      const video=yt ? player?.querySelector('video') : document.querySelector('.bpx-player-video-wrap video');
      if(!video || video.readyState<2 || !Number.isFinite(video.duration) || video.duration<=0) return null;
      const bv=u.hostname==='player.bilibili.com'?u.searchParams.get('bvid'):u.pathname.match(/\/video\/(BV[0-9A-Za-z]+)/)?.[1];
      const key=yt ? 'yt-'+player?.getVideoData?.().video_id : 'bv-'+bv+'-'+(u.searchParams.get('p')||'1');
      if(key!=={expected} || player?.classList.contains('ad-showing')) return null;
      const seek={seek};
      if(seek!==null && seek<video.duration && Math.abs(video.currentTime-seek)>4) {{
        if(!video.seekable.length) return null;
        video.currentTime=seek;
        if(Math.abs(video.currentTime-seek)>4) return null;
      }}
      return {{key,seconds:Math.floor(video.currentTime)}};
    }})()"#
    );
    let (tx, rx) = mpsc::sync_channel(1);
    view.eval_with_callback(script, move |value| {
        let _ = tx.send(value);
    })
    .ok()?;
    let result = rx.recv_timeout(Duration::from_millis(1000)).ok()?;
    let position: MediaPosition = serde_json::from_str(&result).ok()?;
    (position.key == key && position.seconds <= 604800).then_some(position)
}

struct Reader {
    view: Webview,
    status: Arc<Mutex<ReaderStatus>>,
    visible: bool,
}

#[derive(Clone, Copy, Default, Deserialize)]
#[serde(rename_all = "lowercase")]
pub(crate) enum ReaderSlot {
    #[default]
    Primary,
    Companion,
}

impl ReaderSlot {
    fn label(self) -> &'static str {
        match self {
            Self::Primary => "embedded-course",
            Self::Companion => "embedded-course-material",
        }
    }
}

#[derive(Default)]
pub(crate) struct ReaderState {
    primary: Mutex<Option<Reader>>,
    companion: Mutex<Option<Reader>>,
}

impl ReaderState {
    fn lock(&self, slot: Option<ReaderSlot>) -> Result<MutexGuard<'_, Option<Reader>>> {
        match slot.unwrap_or_default() {
            ReaderSlot::Primary => &self.primary,
            ReaderSlot::Companion => &self.companion,
        }
        .lock()
        .map_err(|_| "阅读器状态不可用。".into())
    }
}

pub(crate) fn require_main(view: &Webview) -> Result<()> {
    if view.label() == "main"
        && view.url().is_ok_and(|url| {
            url.scheme() == "http"
                && url.host_str() == Some("127.0.0.1")
                && url.port() == Some(view.state::<super::Control>().port)
        })
    {
        Ok(())
    } else {
        Err("仅自习室主页面可以操作阅读器。".into())
    }
}

fn public_ipv4(ip: Ipv4Addr) -> bool {
    let [a, b, ..] = ip.octets();
    !(ip.is_loopback()
        || ip.is_private()
        || ip.is_link_local()
        || ip.is_broadcast()
        || a == 0
        || a >= 224
        || (a == 100 && (64..=127).contains(&b)))
}

pub(crate) fn online(url: &Url) -> bool {
    if !matches!(url.scheme(), "https" | "http")
        || !url.username().is_empty()
        || url.password().is_some()
    {
        return false;
    }
    let Some(host) = url.host_str() else {
        return false;
    };
    let host = host.trim_matches(['[', ']']).trim_end_matches('.');
    match host.parse::<IpAddr>() {
        Ok(IpAddr::V4(v)) => public_ipv4(v),
        Ok(IpAddr::V6(v)) => match v.to_ipv4() {
            Some(v4) => public_ipv4(v4),
            None => {
                !(v.is_unspecified()
                    || v.is_loopback()
                    || v.is_unique_local()
                    || v.is_unicast_link_local()
                    || v.is_multicast())
            }
        },
        Err(_) => {
            host.contains('.')
                && ![
                    ".localhost",
                    ".local",
                    ".localdomain",
                    ".lan",
                    ".home",
                    ".internal",
                    ".home.arpa",
                    ".test",
                    ".invalid",
                    ".onion",
                ]
                .iter()
                .any(|suffix| host.ends_with(suffix))
        }
    }
}

fn rect(
    main: &Webview,
    x: f64,
    y: f64,
    width: f64,
    height: f64,
    ratio: Option<f64>,
) -> Result<Rect> {
    let window = main.window();
    let ratio = ratio.unwrap_or(window.scale_factor().map_err(|e| e.to_string())?);
    if ![x, y, width, height, ratio].iter().all(|v| v.is_finite())
        || width <= 0.0
        || height <= 0.0
        || ratio <= 0.0
    {
        return Err("页面尚未给阅读区分配有效大小。".into());
    }
    let client = window.inner_size().map_err(|e| e.to_string())?;
    let bound = |pos: f64, max: u32| (pos * ratio).round().clamp(0.0, f64::from(max)) as u32;
    let left = bound(x, client.width);
    let top = bound(y, client.height);
    let w = bound(x + width, client.width).saturating_sub(left);
    let h = bound(y + height, client.height).saturating_sub(top);
    if w == 0 || h == 0 {
        return Err("阅读区位于窗口外。".into());
    }
    Ok(Rect {
        position: PhysicalPosition::new(left as i32, top as i32).into(),
        size: PhysicalSize::new(w, h).into(),
    })
}

// WebView2 COM interfaces belong to the UI thread. Only a plain result is sent back.
fn with_core<T: Send + 'static>(
    view: &Webview,
    task: impl FnOnce(ICoreWebView2) -> Result<T> + Send + 'static,
) -> Result<T> {
    let (tx, rx) = mpsc::sync_channel(1);
    view.with_webview(move |platform| {
        let result = unsafe { platform.controller().CoreWebView2() }
            .map_err(|e| e.to_string())
            .and_then(task);
        let _ = tx.send(result);
    })
    .map_err(|e| e.to_string())?;
    rx.recv_timeout(Duration::from_secs(10))
        .map_err(|_| "阅读组件暂时没有响应。".to_string())?
}

fn observe_completion(view: &Webview, state: Arc<Mutex<ReaderStatus>>) -> Result<()> {
    with_core(view, move |core| unsafe {
        let handler = NavigationCompletedEventHandler::create(Box::new(move |web, args| {
            let (Some(web), Some(args)) = (web, args) else {
                return Ok(());
            };
            let mut source = Default::default();
            web.Source(&mut source)?;
            if webview2_com::take_pwstr(source) == "about:blank" {
                return Ok(());
            }
            let mut success = Default::default();
            let mut error = Default::default();
            args.IsSuccess(&mut success)?;
            args.WebErrorStatus(&mut error)?;
            // A redirect, a second click or switching versions can cancel an earlier navigation.
            if error == COREWEBVIEW2_WEB_ERROR_STATUS_OPERATION_CANCELED {
                return Ok(());
            }
            if let Ok(mut status) = state.lock() {
                status.loading = false;
                status.error = if success.as_bool() {
                    String::new()
                } else if error == COREWEBVIEW2_WEB_ERROR_STATUS_HOST_NAME_NOT_RESOLVED {
                    "无法解析原站域名。请检查网络或切换学习资料。".into()
                } else if error == COREWEBVIEW2_WEB_ERROR_STATUS_TIMEOUT {
                    "连接原站超时。可以重试或切换学习资料。".into()
                } else {
                    format!(
                        "原站未能加载（WebView2 错误 {}）。可以重试或切换学习资料。",
                        error.0
                    )
                };
            }
            Ok(())
        }));
        core.add_NavigationCompleted(&handler, &mut 0)
            .map_err(|e| e.to_string())
    })
}

fn create(main: &Webview, bounds: Rect, url: &Url, slot: ReaderSlot) -> Result<Reader> {
    let state = Arc::new(Mutex::new(ReaderStatus::default()));
    let navigation = state.clone();
    let app = main.app_handle().clone();
    let builder = WebviewBuilder::new(
        slot.label(),
        WebviewUrl::External(Url::parse("about:blank").unwrap()),
    )
    .use_https_scheme(true)
    .data_directory(app.state::<PathBuf>().inner().clone())
    .focused(false)
    .on_navigation(move |target| {
        let Ok(mut s) = navigation.lock() else {
            return false;
        };
        if target.as_str() == "about:blank" && s.url.is_empty() {
            return true;
        }
        if !online(target) {
            return false;
        }
        s.url = target.as_str().to_owned();
        s.loading = true;
        s.error.clear();
        true
    })
    .on_new_window(move |target, _| {
        if online(&target) {
            if let Some(child) = app.get_webview(slot.label()) {
                tauri::async_runtime::spawn_blocking(move || {
                    let _ = child.navigate(target);
                });
            }
        }
        NewWindowResponse::Deny
    });
    let view = main
        .window()
        .add_child(builder, bounds.position, bounds.size)
        .map_err(|e| e.to_string())?;
    let start = observe_completion(&view, state.clone())
        .and_then(|_| view.navigate(url.clone()).map_err(|e| e.to_string()));
    if let Err(e) = start {
        let _ = view.close();
        return Err(e);
    }
    Ok(Reader {
        view,
        status: state,
        visible: true,
    })
}

impl Reader {
    fn resize(&mut self, bounds: Rect) -> Result<()> {
        self.view.set_bounds(bounds).map_err(|e| e.to_string())?;
        if !self.visible {
            self.view.show().map_err(|e| e.to_string())?;
            self.visible = true;
        }
        Ok(())
    }
}

#[tauri::command]
pub(crate) async fn reader_open(
    webview: Webview,
    slot: Option<ReaderSlot>,
    url: String,
    x: f64,
    y: f64,
    width: f64,
    height: f64,
    pixel_ratio: Option<f64>,
) -> Result<()> {
    require_main(&webview)?;
    let url = Url::parse(&url)
        .ok()
        .filter(online)
        .ok_or("请输入公开课程或文章的 HTTP(S) 地址。")?;
    let bounds = rect(&webview, x, y, width, height, pixel_ratio)?;
    let state = webview.state::<ReaderState>();
    let mut active = state.lock(slot)?;
    if let Some(reader) = active.as_mut() {
        reader.resize(bounds)?;
        reader.view.navigate(url).map_err(|e| e.to_string())
    } else {
        *active = Some(create(&webview, bounds, &url, slot.unwrap_or_default())?);
        Ok(())
    }
}

#[tauri::command]
pub(crate) async fn reader_resize(
    webview: Webview,
    slot: Option<ReaderSlot>,
    x: f64,
    y: f64,
    width: f64,
    height: f64,
    pixel_ratio: Option<f64>,
) -> Result<()> {
    require_main(&webview)?;
    let state = webview.state::<ReaderState>();
    let mut active = state.lock(slot)?;
    let Some(reader) = active.as_mut() else {
        return Ok(());
    };
    if width <= 0.0 || height <= 0.0 {
        if reader.visible {
            reader.view.hide().map_err(|e| e.to_string())?;
            reader.visible = false;
        }
        return Ok(());
    }
    reader.resize(rect(&webview, x, y, width, height, pixel_ratio)?)
}

#[tauri::command]
pub(crate) async fn reader_close(webview: Webview, slot: Option<ReaderSlot>) -> Result<()> {
    require_main(&webview)?;
    let state = webview.state::<ReaderState>();
    let mut active = state.lock(slot)?;
    if let Some(reader) = active.as_ref() {
        reader.view.close().map_err(|e| e.to_string())?;
        active.take();
    }
    Ok(())
}

#[tauri::command]
pub(crate) async fn reader_action(
    webview: Webview,
    action: String,
    slot: Option<ReaderSlot>,
    original_url: Option<String>,
) -> Result<()> {
    require_main(&webview)?;
    let state = webview.state::<ReaderState>();
    let active = state.lock(slot)?;
    let reader = active.as_ref().ok_or("请先打开一篇课程或文章。")?;
    match action.as_str() {
        "back" | "forward" => with_core(&reader.view, move |core| unsafe {
            if action == "back" {
                core.GoBack()
            } else {
                core.GoForward()
            }
            .map_err(|e| e.to_string())
        }),
        "reload" => reader.view.reload().map_err(|e| e.to_string()),
        "browser" => {
            let current = reader
                .status
                .lock()
                .map_err(|_| "无法取得原站地址。")?
                .url
                .clone();
            let url = original_url
                .as_deref()
                .and_then(|s| Url::parse(s).ok())
                .filter(online)
                .or_else(|| reader.view.url().ok())
                .filter(online)
                .or_else(|| Url::parse(&current).ok().filter(online))
                .ok_or("无法取得原站地址。")?;
            super::open_web_link(url.to_string())
        }
        _ => Err("未知阅读操作。".into()),
    }
}

#[tauri::command]
pub(crate) async fn reader_status(
    webview: Webview,
    slot: Option<ReaderSlot>,
    media_key: Option<String>,
    resume_seconds: Option<u32>,
) -> Result<ReaderStatus> {
    require_main(&webview)?;
    let state = webview.state::<ReaderState>();
    let active = state.lock(slot)?;
    let Some(reader) = active.as_ref() else {
        return Ok(ReaderStatus::default());
    };
    let mut status = reader
        .status
        .lock()
        .map_err(|_| "无法取得原站状态。")?
        .clone();
    let (back, forward) = with_core(&reader.view, |core| unsafe {
        let mut back = Default::default();
        let mut forward = Default::default();
        core.CanGoBack(&mut back).map_err(|e| e.to_string())?;
        core.CanGoForward(&mut forward).map_err(|e| e.to_string())?;
        Ok((back.as_bool(), forward.as_bool()))
    })?;
    status.can_back = back;
    status.can_forward = forward;
    if let Ok(url) = reader.view.url() {
        if online(&url) {
            if let Some(key) = media_key.as_deref().filter(|s| s.len() < 80) {
                status.media = read_position(&reader.view, &url, key, resume_seconds);
                // Site analytics or sidebars can continue loading after the player is ready.
                if status.media.is_some() {
                    status.loading = false;
                    status.error.clear();
                }
            }
            if !status.loading {
                status.url = url.to_string();
            }
        }
    }
    Ok(status)
}
