//! 实时纪要 / 思维链：主窗右侧平滑展宽 + 独立可吸附伴随浮窗（macOS 原生打磨 + Windows 接口）。
//!
//! 网页 → 壳：隐藏 iframe 导航 `tingdao-companion://<action>?...`，在 `on_navigation` 拦截并返回 `false`，
//! 所有窗口与 AppKit 调用均通过 `std::thread::spawn` + `run_on_main_thread` 离开导航决策回调后执行。
//! 壳 → 网页：`window.eval(...)` 回调 `window.tingdaoChain` / `window.tingdaoCompanion`。

use std::io::Write;
use std::net::{SocketAddr, TcpStream};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{LazyLock, Mutex};
use std::time::{Duration, Instant};

use tauri::{LogicalPosition, LogicalSize, Manager, WebviewUrl, WebviewWindowBuilder};

pub const COMPANION_SCHEME: &str = "tingdao-companion";
pub const COMPANION_LABEL: &str = "companion";

const DEFAULT_WIDTH: f64 = 296.0;
const DEFAULT_HEIGHT: f64 = 540.0;
const MIN_WIDTH: f64 = 272.0;
const MIN_HEIGHT: f64 = 400.0;
const CHAIN_EXT_WIDTH: f64 = 288.0;
const RECORDING_COMPACT_WIDTH: f64 = 760.0;
const RECORDING_COMPACT_HEIGHT: f64 = 552.0;
const MIN_MAIN_HEIGHT: f64 = 520.0;
const HANDLE_WIDTH: f64 = 28.0;
const HANDLE_HEIGHT: f64 = 76.0;
const SNAP_THRESHOLD: f64 = 14.0;
const DOCK_SNAP_THRESHOLD: f64 = 32.0;
const SNAP_GAP: f64 = 8.0;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct LogicalRect {
    pub x: f64,
    pub y: f64,
    pub w: f64,
    pub h: f64,
}

#[derive(Clone, Copy, Debug)]
struct PendingExpand {
    gen: u64,
    start_x: f64,
    start_w: f64,
    target_x: f64,
    target_w: f64,
}

#[derive(Default)]
struct CompanionState {
    expanded_orig_w: Option<f64>,
    expanded_orig_x: Option<f64>,
    recording_orig_w: Option<f64>,
    recording_orig_h: Option<f64>,
    recording_orig_x: Option<f64>,
    recording_orig_y: Option<f64>,
    saved_webview_mask: Option<usize>,
    pending_expand: Option<PendingExpand>,
    pinned: bool,
    handle_mode: bool,
    saved_width: f64,
    saved_height: f64,
    saved_handle_y: Option<f64>,
    saved_x: Option<f64>,
    saved_y: Option<f64>,
    snapped_edge: Option<String>,
    dock_preview_side: Option<String>,
    ignore_move_until: Option<Instant>,
}

static STATE: LazyLock<Mutex<CompanionState>> = LazyLock::new(|| {
    Mutex::new(CompanionState {
        expanded_orig_w: None,
        expanded_orig_x: None,
        recording_orig_w: None,
        recording_orig_h: None,
        recording_orig_x: None,
        recording_orig_y: None,
        saved_webview_mask: None,
        pending_expand: None,
        pinned: true,
        handle_mode: false,
        saved_width: DEFAULT_WIDTH,
        saved_height: DEFAULT_HEIGHT,
        saved_handle_y: None,
        saved_x: None,
        saved_y: None,
        snapped_edge: None,
        dock_preview_side: None,
        ignore_move_until: None,
    })
});

static MOVE_GEN: AtomicU64 = AtomicU64::new(0);
static FRAME_ANIM_GEN: AtomicU64 = AtomicU64::new(0);
static SNAPPING_GUARD: AtomicBool = AtomicBool::new(false);

pub fn parse_companion_url(raw: &str) -> Option<(String, Vec<(String, String)>)> {
    let url = tauri::Url::parse(raw).ok()?;
    if url.scheme() != COMPANION_SCHEME {
        return None;
    }
    let host = url.host_str().unwrap_or("").to_string();
    if host.is_empty() {
        return None;
    }
    let params = url
        .query_pairs()
        .map(|(k, v)| (k.into_owned(), v.into_owned()))
        .collect();
    Some((host, params))
}

fn param_f64(params: &[(String, String)], key: &str, default: f64) -> f64 {
    params
        .iter()
        .find(|(k, _)| k == key)
        .and_then(|(_, v)| v.parse::<f64>().ok())
        .filter(|v| v.is_finite())
        .unwrap_or(default)
}

fn param_bool(params: &[(String, String)], key: &str, default: bool) -> bool {
    params
        .iter()
        .find(|(k, _)| k == key)
        .map(|(_, v)| v != "0" && v != "false")
        .unwrap_or(default)
}

fn param_u64(params: &[(String, String)], key: &str) -> Option<u64> {
    params
        .iter()
        .find(|(k, _)| k == key)
        .and_then(|(_, v)| v.parse::<u64>().ok())
}

/// 录音态自动收窄 / 停录恢复宽高：保持窗口中心稳定，并约束在当前屏幕工作区内。
pub fn compute_recording_bounds_rect(
    cur: LogicalRect,
    target_w: f64,
    target_h: f64,
    work: LogicalRect,
) -> LogicalRect {
    let max_w = (work.w - SNAP_GAP * 2.0).max(RECORDING_COMPACT_WIDTH);
    let max_h = (work.h - SNAP_GAP * 2.0).max(MIN_MAIN_HEIGHT);
    let new_w = target_w.clamp(RECORDING_COMPACT_WIDTH, max_w);
    let new_h = target_h.clamp(MIN_MAIN_HEIGHT, max_h);
    let min_x = work.x + SNAP_GAP;
    let max_x = (work.x + work.w - SNAP_GAP - new_w).max(min_x);
    let min_y = work.y + SNAP_GAP;
    let max_y = (work.y + work.h - SNAP_GAP - new_h).max(min_y);
    let new_x = (cur.x + (cur.w - new_w) * 0.5).clamp(min_x, max_x);
    let new_y = (cur.y + (cur.h - new_h) * 0.5).clamp(min_y, max_y);
    LogicalRect { x: new_x, y: new_y, w: new_w, h: new_h }
}

/// 向右展宽主窗时计算新位置与宽度：默认锚定左上角，若右侧屏幕空间不足则向左适度让位并保持顶部齐平。
pub fn compute_expand_rect(
    orig_x: f64,
    orig_w: f64,
    delta: f64,
    work_left: f64,
    work_right: f64,
) -> (f64, f64) {
    let avail_w = (work_right - work_left - SNAP_GAP * 2.0).max(orig_w);
    let new_w = (orig_w + delta).min(avail_w);
    let max_right = work_right - SNAP_GAP;
    let new_x = if orig_x + new_w > max_right {
        (max_right - new_w).max(work_left + SNAP_GAP)
    } else {
        orig_x
    };
    (new_x, new_w)
}

/// 检测悬浮窗是否进入主窗左右吸附回靠区（用于显示呼吸弧形指示器并在松手后自动回靠进主窗）。
pub fn detect_main_dock_zone(
    x: f64,
    y: f64,
    w: f64,
    h: f64,
    main_rect: Option<LogicalRect>,
) -> Option<&'static str> {
    let m = main_rect?;
    let overlap_y = (y + h).min(m.y + m.h) - y.max(m.y);
    if overlap_y < 40.0 {
        return None;
    }
    let main_right = m.x + m.w;
    if x <= main_right + DOCK_SNAP_THRESHOLD && x >= main_right - 140.0 {
        return Some("right");
    }
    if x + w >= m.x - DOCK_SNAP_THRESHOLD && x + w <= m.x + 140.0 {
        return Some("left");
    }
    None
}

/// 自动边缘吸附：检测屏幕工作区左/右/上边缘及主窗左/右边缘（阈值 14px，留 8px 呼吸间距）。
pub fn compute_snap_position(
    x: f64,
    y: f64,
    w: f64,
    h: f64,
    work: LogicalRect,
    main_rect: Option<LogicalRect>,
) -> Option<(f64, f64, String)> {
    let mut nx = x;
    let mut ny = y;
    let mut snapped_x_edge: Option<&str> = None;
    let mut snapped_y_edge: Option<&str> = None;

    let left_target = work.x + SNAP_GAP;
    let right_target = work.x + work.w - w - SNAP_GAP;
    let top_target = work.y + SNAP_GAP;

    if (x - left_target).abs() <= SNAP_THRESHOLD {
        nx = left_target;
        snapped_x_edge = Some("screen-left");
    } else if (x - right_target).abs() <= SNAP_THRESHOLD {
        nx = right_target;
        snapped_x_edge = Some("screen-right");
    } else if let Some(m) = main_rect {
        let main_right = m.x + m.w + SNAP_GAP;
        let main_left = m.x - w - SNAP_GAP;
        if (x - main_right).abs() <= SNAP_THRESHOLD {
            nx = main_right;
            snapped_x_edge = Some("main-right");
        } else if (x - main_left).abs() <= SNAP_THRESHOLD {
            nx = main_left;
            snapped_x_edge = Some("main-left");
        }
    }

    if (y - top_target).abs() <= SNAP_THRESHOLD {
        ny = top_target;
        snapped_y_edge = Some("screen-top");
    }

    if snapped_x_edge.is_none() && snapped_y_edge.is_none() {
        return None;
    }

    let min_x = work.x + 4.0;
    let max_x = (work.x + work.w - w - 4.0).max(min_x);
    let min_y = work.y + 4.0;
    let max_y = (work.y + work.h - h - 4.0).max(min_y);
    let edge = snapped_x_edge.or(snapped_y_edge).unwrap_or("screen").to_string();
    Some((nx.clamp(min_x, max_x), ny.clamp(min_y, max_y), edge))
}

fn monitor_work_logical(window: &tauri::WebviewWindow) -> Option<LogicalRect> {
    let monitor = window.current_monitor().ok()??;
    let scale = monitor.scale_factor();
    let wa = monitor.work_area();
    Some(LogicalRect {
        x: wa.position.x as f64 / scale,
        y: wa.position.y as f64 / scale,
        w: wa.size.width as f64 / scale,
        h: wa.size.height as f64 / scale,
    })
}

fn window_logical_rect(window: &tauri::WebviewWindow) -> Option<LogicalRect> {
    let scale = window.scale_factor().ok()?;
    let pos = window.outer_position().ok()?;
    let size = window.outer_size().ok()?;
    Some(LogicalRect {
        x: pos.x as f64 / scale,
        y: pos.y as f64 / scale,
        w: size.width as f64 / scale,
        h: size.height as f64 / scale,
    })
}

#[cfg(target_os = "macos")]
fn decouple_webview_width(window: &tauri::WebviewWindow, target_w: f64) {
    let _ = window.with_webview(move |webview| unsafe {
        use objc2_app_kit::{NSAutoresizingMaskOptions, NSView, NSWindow};
        use objc2_foundation::{NSPoint, NSRect, NSSize};

        let ns_win = &*(webview.ns_window() as *const NSWindow);
        let ns_view = &*(webview.inner() as *const NSView);

        let cur_mask = ns_view.autoresizingMask();
        {
            let mut st = STATE.lock().unwrap();
            st.saved_webview_mask.get_or_insert(cur_mask.bits());
        }
        let frozen_mask = NSAutoresizingMaskOptions::from_bits_retain(
            cur_mask.bits() & !NSAutoresizingMaskOptions::ViewWidthSizable.bits(),
        );
        ns_view.setAutoresizingMask(frozen_mask);

        let content_h = ns_view
            .superview()
            .map(|v| v.bounds().size.height)
            .or_else(|| ns_win.contentView().map(|v| v.bounds().size.height))
            .unwrap_or_else(|| ns_view.frame().size.height);
        let cur_frame = ns_view.frame();
        if (cur_frame.size.width - target_w).abs() > 0.5 || cur_frame.origin.x.abs() > 0.5 {
            ns_view.setFrame(NSRect::new(
                NSPoint::new(0.0, 0.0),
                NSSize::new(target_w, content_h),
            ));
        }
    });
}

#[cfg(not(target_os = "macos"))]
fn decouple_webview_width(_window: &tauri::WebviewWindow, _target_w: f64) {}

#[cfg(target_os = "macos")]
fn restore_webview_width(window: &tauri::WebviewWindow) {
    let saved_bits = STATE.lock().unwrap().saved_webview_mask.take();
    let Some(bits) = saved_bits else { return };
    let _ = window.with_webview(move |webview| unsafe {
        use objc2_app_kit::{NSAutoresizingMaskOptions, NSView, NSWindow};

        let ns_win = &*(webview.ns_window() as *const NSWindow);
        let ns_view = &*(webview.inner() as *const NSView);
        ns_view.setAutoresizingMask(NSAutoresizingMaskOptions::from_bits_retain(bits));
        if let Some(parent) = ns_view.superview().or_else(|| ns_win.contentView()) {
            ns_view.setFrame(parent.bounds());
        }
    });
}

#[cfg(not(target_os = "macos"))]
fn restore_webview_width(_window: &tauri::WebviewWindow) {}

#[cfg(target_os = "macos")]
fn window_ns_origin_y(window: &tauri::WebviewWindow) -> Option<f64> {
    use std::sync::mpsc;
    let (tx, rx) = mpsc::channel();
    let _ = window.with_webview(move |webview| unsafe {
        use objc2_app_kit::NSWindow;
        let ns_win = &*(webview.ns_window() as *const NSWindow);
        let _ = tx.send(ns_win.frame().origin.y);
    });
    rx.try_recv().ok()
}

#[cfg(target_os = "macos")]
fn set_window_frame_immediate(
    window: &tauri::WebviewWindow,
    new_x: f64,
    new_ns_y: Option<f64>,
    new_w: f64,
    new_h: Option<f64>,
    frozen_webview_w: Option<f64>,
) {
    let _ = window.with_webview(move |webview| unsafe {
        use objc2_app_kit::{NSView, NSWindow};
        use objc2_foundation::{NSPoint, NSRect, NSSize};

        let ns_win = &*(webview.ns_window() as *const NSWindow);
        let mut frame = ns_win.frame();
        frame.origin.x = new_x;
        if let Some(ny) = new_ns_y {
            frame.origin.y = ny;
        }
        frame.size.width = new_w;
        if let Some(nh) = new_h {
            frame.size.height = nh;
        }
        ns_win.setFrame_display(frame, true);

        if let Some(fw) = frozen_webview_w {
            let ns_view = &*(webview.inner() as *const NSView);
            let vf = ns_view.frame();
            if (vf.size.width - fw).abs() > 0.5 || vf.origin.x.abs() > 0.5 {
                ns_view.setFrame(NSRect::new(
                    NSPoint::new(0.0, vf.origin.y),
                    NSSize::new(fw, vf.size.height),
                ));
            }
        }
    });
}

#[cfg(not(target_os = "macos"))]
fn set_window_frame_immediate(
    window: &tauri::WebviewWindow,
    new_x: f64,
    new_y: Option<f64>,
    new_w: f64,
    new_h: Option<f64>,
    _frozen_webview_w: Option<f64>,
) {
    if let Some(rect) = window_logical_rect(window) {
        let _ = window.set_position(LogicalPosition::new(new_x, new_y.unwrap_or(rect.y)));
        let _ = window.set_size(LogicalSize::new(new_w, new_h.unwrap_or(rect.h)));
    }
}

/// 非阻塞缓出窗口几何动画：支持仅宽动画（实时纪要擦除显露/收起）与宽高联动动画（录音态收窄/恢复）。
fn animate_main_window_rect(
    app: tauri::AppHandle,
    gen: u64,
    start: LogicalRect,
    target: LogicalRect,
    animate_vertical: bool,
    frozen_webview_w: Option<f64>,
    phase: &'static str,
) {
    #[cfg(target_os = "macos")]
    let ns_y_span: Option<(f64, f64)> = if animate_vertical {
        app.get_webview_window("main")
            .and_then(|w| window_ns_origin_y(&w))
            .map(|start_ns_y| {
                let target_ns_y = start_ns_y + (start.h - target.h) - (target.y - start.y);
                (start_ns_y, target_ns_y)
            })
    } else {
        None
    };

    let duration_ms: f64 = if phase == "expand" || phase == "rec-compact" || phase == "rec-restore" {
        260.0
    } else {
        220.0
    };
    std::thread::spawn(move || {
        let started = Instant::now();
        loop {
            if FRAME_ANIM_GEN.load(Ordering::SeqCst) != gen {
                return;
            }
            let elapsed = started.elapsed().as_secs_f64() * 1000.0;
            let raw_t = (elapsed / duration_ms).clamp(0.0, 1.0);
            let eased = 1.0 - (1.0 - raw_t).powi(3);
            let cur_x = start.x + (target.x - start.x) * eased;
            let cur_w = start.w + (target.w - start.w) * eased;
            let cur_h = if animate_vertical {
                Some(start.h + (target.h - start.h) * eased)
            } else {
                None
            };
            #[cfg(target_os = "macos")]
            let cur_y = ns_y_span.map(|(sy, ty)| sy + (ty - sy) * eased);
            #[cfg(not(target_os = "macos"))]
            let cur_y = if animate_vertical {
                Some(start.y + (target.y - start.y) * eased)
            } else {
                None
            };
            let is_done = raw_t >= 1.0;

            let app_step = app.clone();
            let _ = app.run_on_main_thread(move || {
                if FRAME_ANIM_GEN.load(Ordering::SeqCst) != gen {
                    return;
                }
                if let Some(main_win) = app_step.get_webview_window("main") {
                    set_window_frame_immediate(&main_win, cur_x, cur_y, cur_w, cur_h, frozen_webview_w);
                    if is_done {
                        restore_webview_width(&main_win);
                        let _ = main_win.eval(format!(
                            "window.tingdaoChain?.onWindowAnimEnd?.('{phase}')"
                        ));
                    }
                }
            });

            if is_done {
                return;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
    });
}

fn animate_main_window_frame(
    app: tauri::AppHandle,
    gen: u64,
    start_x: f64,
    start_w: f64,
    target_x: f64,
    target_w: f64,
    frozen_webview_w: Option<f64>,
    phase: &'static str,
) {
    animate_main_window_rect(
        app,
        gen,
        LogicalRect { x: start_x, y: 0.0, w: start_w, h: 0.0 },
        LogicalRect { x: target_x, y: 0.0, w: target_w, h: 0.0 },
        false,
        frozen_webview_w,
        phase,
    );
}

#[cfg(target_os = "macos")]
fn apply_companion_native_style(window: &tauri::WebviewWindow, pinned: bool, focus: bool) {
    let _ = window.with_webview(move |webview| unsafe {
        use objc2::msg_send;
        use objc2::runtime::AnyObject;
        use objc2_app_kit::NSWindowCollectionBehavior;
        let ns_win = &*(webview.ns_window() as *const objc2_app_kit::NSWindow);
        // 隐藏标准交通灯钮，保留原生圆角与窗口阴影，避免遮挡左侧录音状态红点与计时器。
        for btn_kind in [0usize, 1usize, 2usize] {
            let btn: *mut AnyObject = msg_send![ns_win, standardWindowButton: btn_kind];
            if !btn.is_null() {
                let _: () = msg_send![btn, setHidden: true];
            }
        }
        ns_win.setLevel(if pinned { 3 } else { 0 });
        ns_win.setCollectionBehavior(
            NSWindowCollectionBehavior::CanJoinAllSpaces | NSWindowCollectionBehavior::FullScreenAuxiliary,
        );
        ns_win.setHidesOnDeactivate(false);
        if !focus {
            ns_win.orderFrontRegardless();
        }
    });
    if focus {
        let _ = window.set_focus();
    }
}

#[cfg(target_os = "windows")]
fn apply_companion_native_style(window: &tauri::WebviewWindow, pinned: bool, focus: bool) {
    let _ = window.set_always_on_top(pinned);
    if let Ok(hwnd) = window.hwnd() {
        crate::apply_selfdrawn_frame(hwnd.0 as isize);
    }
    if focus {
        let _ = window.set_focus();
    }
}

#[cfg(all(not(target_os = "macos"), not(target_os = "windows")))]
fn apply_companion_native_style(window: &tauri::WebviewWindow, pinned: bool, focus: bool) {
    let _ = window.set_always_on_top(pinned);
    if focus {
        let _ = window.set_focus();
    }
}

fn start_pending_expand(app: &tauri::AppHandle, gen: u64) {
    let pending = {
        let mut st = STATE.lock().unwrap();
        if st.pending_expand.map(|p| p.gen) == Some(gen) {
            st.pending_expand.take()
        } else {
            None
        }
    };
    let Some(p) = pending else { return };
    if FRAME_ANIM_GEN.load(Ordering::SeqCst) != gen {
        return;
    }
    animate_main_window_frame(
        app.clone(),
        gen,
        p.start_x,
        p.start_w,
        p.target_x,
        p.target_w,
        Some(p.target_w),
        "expand",
    );
}

fn set_recording_compact(app: &tauri::AppHandle, compact: bool, target_w: f64, target_h: f64) {
    let Some(main_win) = app.get_webview_window("main") else { return };
    let Some(rect) = window_logical_rect(&main_win) else { return };
    let work = monitor_work_logical(&main_win).unwrap_or(LogicalRect {
        x: 0.0,
        y: 0.0,
        w: rect.x + rect.w + 40.0,
        h: rect.y + rect.h + 100.0,
    });
    if compact {
        let clamped_w = target_w.max(RECORDING_COMPACT_WIDTH);
        let clamped_h = target_h.max(MIN_MAIN_HEIGHT);
        let should_shrink = {
            let mut st = STATE.lock().unwrap();
            if st.recording_orig_w.is_some() || st.recording_orig_h.is_some() || st.expanded_orig_w.is_some() {
                false
            } else if rect.w > clamped_w + 1.0 || rect.h > clamped_h + 1.0 {
                st.recording_orig_w = Some(rect.w);
                st.recording_orig_h = Some(rect.h);
                st.recording_orig_x = Some(rect.x);
                st.recording_orig_y = Some(rect.y);
                true
            } else {
                false
            }
        };
        if !should_shrink {
            return;
        }
        let next = compute_recording_bounds_rect(rect, rect.w.min(clamped_w), rect.h.min(clamped_h), work);
        if (rect.w - next.w).abs() < 0.5
            && (rect.h - next.h).abs() < 0.5
            && (rect.x - next.x).abs() < 0.5
            && (rect.y - next.y).abs() < 0.5
        {
            return;
        }
        let gen = FRAME_ANIM_GEN.fetch_add(1, Ordering::SeqCst) + 1;
        restore_webview_width(&main_win);
        animate_main_window_rect(app.clone(), gen, rect, next, true, None, "rec-compact");
    } else {
        let (restore_w, restore_h) = {
            let mut st = STATE.lock().unwrap();
            st.pending_expand = None;
            let rec_w = st.recording_orig_w.take();
            let rec_h = st.recording_orig_h.take();
            let _ = st.recording_orig_x.take();
            let _ = st.recording_orig_y.take();
            let exp_w = st.expanded_orig_w.take();
            let _ = st.expanded_orig_x.take();
            (rec_w.or(exp_w), rec_h)
        };
        if restore_w.is_none() && restore_h.is_none() {
            restore_webview_width(&main_win);
            return;
        }
        let next = compute_recording_bounds_rect(
            rect,
            restore_w.unwrap_or(rect.w),
            restore_h.unwrap_or(rect.h),
            work,
        );
        if (rect.w - next.w).abs() < 0.5
            && (rect.h - next.h).abs() < 0.5
            && (rect.x - next.x).abs() < 0.5
            && (rect.y - next.y).abs() < 0.5
        {
            restore_webview_width(&main_win);
            return;
        }
        let gen = FRAME_ANIM_GEN.fetch_add(1, Ordering::SeqCst) + 1;
        restore_webview_width(&main_win);
        animate_main_window_rect(app.clone(), gen, rect, next, true, None, "rec-restore");
    }
}

fn expand_main(app: &tauri::AppHandle, delta: f64) {
    let Some(main_win) = app.get_webview_window("main") else { return };
    let Some(rect) = window_logical_rect(&main_win) else { return };
    let work = monitor_work_logical(&main_win).unwrap_or(LogicalRect {
        x: 0.0,
        y: 0.0,
        w: rect.x + rect.w + delta + 40.0,
        h: rect.h + 100.0,
    });
    let (orig_x, orig_w) = {
        let mut st = STATE.lock().unwrap();
        let ow = *st.expanded_orig_w.get_or_insert(rect.w);
        let ox = *st.expanded_orig_x.get_or_insert(rect.x);
        (ox, ow)
    };
    let (new_x, new_w) = compute_expand_rect(orig_x, orig_w, delta, work.x, work.x + work.w);
    if (rect.w - new_w).abs() < 0.5 && (rect.x - new_x).abs() < 0.5 {
        restore_webview_width(&main_win);
        let _ = main_win.eval("window.tingdaoChain?.onWindowAnimEnd?.('expand')");
        return;
    }
    let gen = FRAME_ANIM_GEN.fetch_add(1, Ordering::SeqCst) + 1;
    #[cfg(target_os = "macos")]
    {
        // 先将 WKWebView 宽度解耦并预扩至目标宽度，让 WebKit 在原窗口宽外侧完成一次完整布局与光栅化；
        // 前端双 rAF 确认上屏后再回调 expand-go，仅动画 NSWindow 裁切框即可实现零停帧同步擦除显现。
        decouple_webview_width(&main_win, new_w);
        {
            let mut st = STATE.lock().unwrap();
            st.pending_expand = Some(PendingExpand {
                gen,
                start_x: rect.x,
                start_w: rect.w,
                target_x: new_x,
                target_w: new_w,
            });
        }
        let _ = main_win.eval(format!("window.tingdaoChain?.onPreExpandReady?.({gen})"));
        let app_watch = app.clone();
        std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(120));
            if FRAME_ANIM_GEN.load(Ordering::SeqCst) == gen {
                let app_ui = app_watch.clone();
                let _ = app_watch.run_on_main_thread(move || start_pending_expand(&app_ui, gen));
            }
        });
    }
    #[cfg(not(target_os = "macos"))]
    {
        animate_main_window_frame(app.clone(), gen, rect.x, rect.w, new_x, new_w, None, "expand");
    }
}

fn collapse_main(app: &tauri::AppHandle) {
    let Some(main_win) = app.get_webview_window("main") else { return };
    let (orig_w, orig_x) = {
        let mut st = STATE.lock().unwrap();
        st.pending_expand = None;
        (st.expanded_orig_w.take(), st.expanded_orig_x.take())
    };
    let Some(orig_w) = orig_w else {
        restore_webview_width(&main_win);
        let _ = main_win.eval("window.tingdaoChain?.onWindowAnimEnd?.('collapse')");
        return;
    };
    if let Some(cur) = window_logical_rect(&main_win) {
        let target_x = orig_x.unwrap_or(cur.x);
        if (cur.w - orig_w).abs() < 0.5 && (cur.x - target_x).abs() < 0.5 {
            restore_webview_width(&main_win);
            let _ = main_win.eval("window.tingdaoChain?.onWindowAnimEnd?.('collapse')");
            return;
        }
        let gen = FRAME_ANIM_GEN.fetch_add(1, Ordering::SeqCst) + 1;
        #[cfg(target_os = "macos")]
        let frozen_w = {
            decouple_webview_width(&main_win, cur.w);
            Some(cur.w)
        };
        #[cfg(not(target_os = "macos"))]
        let frozen_w = None;
        animate_main_window_frame(
            app.clone(),
            gen,
            cur.x,
            cur.w,
            target_x,
            orig_w,
            frozen_w,
            "collapse",
        );
    }
}

#[cfg(target_os = "macos")]
fn is_mouse_button_down() -> bool {
    objc2_app_kit::NSEvent::pressedMouseButtons() != 0
}

#[cfg(not(target_os = "macos"))]
fn is_mouse_button_down() -> bool {
    false
}

fn set_main_snap_indicator(app: &tauri::AppHandle, side: Option<&str>, immediate: bool) {
    let changed = {
        let mut st = STATE.lock().unwrap();
        let next = side.map(|s| s.to_string());
        if st.dock_preview_side == next {
            false
        } else {
            st.dock_preview_side = next;
            true
        }
    };
    if !changed {
        return;
    }
    if let Some(main_win) = app.get_webview_window("main") {
        let js = match side {
            Some(s) => format!("window.tingdaoChain?.setSnapIndicator?.('{s}')"),
            None if immediate => "window.tingdaoChain?.setSnapIndicator?.(null, true)".to_string(),
            None => "window.tingdaoChain?.setSnapIndicator?.(null)".to_string(),
        };
        let _ = main_win.eval(js);
    }
}

fn update_dock_preview(app: &tauri::AppHandle) {
    if STATE.lock().unwrap().handle_mode {
        set_main_snap_indicator(app, None, true);
        return;
    }
    let Some(win) = app.get_webview_window(COMPANION_LABEL) else {
        set_main_snap_indicator(app, None, true);
        return;
    };
    if !win.is_visible().unwrap_or(false) {
        set_main_snap_indicator(app, None, true);
        return;
    }
    #[cfg(target_os = "macos")]
    if !is_mouse_button_down() {
        set_main_snap_indicator(app, None, false);
        return;
    }
    let Some(rect) = window_logical_rect(&win) else { return };
    let main_rect = app.get_webview_window("main").and_then(|w| window_logical_rect(&w));
    let side = detect_main_dock_zone(rect.x, rect.y, rect.w, rect.h, main_rect);
    set_main_snap_indicator(app, side, false);
}

fn dock_companion_into_main(app: &tauri::AppHandle) {
    set_main_snap_indicator(app, None, false);
    {
        let mut st = STATE.lock().unwrap();
        st.handle_mode = false;
    }
    if let Some(win) = app.get_webview_window(COMPANION_LABEL) {
        let _ = win.hide();
    }
    // 先通知主窗立即清掉指示器、锁定 .main 宽度并挂载纪要面板，主窗完成首帧绘制后再回调 expand 平滑擦除拓宽。
    if let Some(main_win) = app.get_webview_window("main") {
        let _ = main_win.eval("window.tingdaoChain?.onDocked?.()");
    }
}

fn open_or_show_companion(app: &tauri::AppHandle, init_x: f64, init_y: f64) {
    let pinned = {
        let mut st = STATE.lock().unwrap();
        st.ignore_move_until = Some(Instant::now() + Duration::from_millis(450));
        st.pinned
    };
    if let Some(win) = app.get_webview_window(COMPANION_LABEL) {
        SNAPPING_GUARD.store(true, Ordering::SeqCst);
        let _ = win.set_min_size(Some(LogicalSize::new(MIN_WIDTH, MIN_HEIGHT)));
        let _ = win.set_position(LogicalPosition::new(init_x, init_y));
        let _ = win.set_size(LogicalSize::new(DEFAULT_WIDTH, DEFAULT_HEIGHT));
        SNAPPING_GUARD.store(false, Ordering::SeqCst);
        let _ = win.show();
        apply_companion_native_style(&win, pinned, false);
        let _ = win.eval("window.tingdaoCompanion?.setHandle?.(false)");
        let _ = win.eval(format!("window.tingdaoCompanion?.setPinned?.({pinned})"));
        return;
    }

    let Some(port) = crate::backend_port() else { return };
    let Ok(url) = format!("http://127.0.0.1:{port}/companion").parse::<tauri::Url>() else { return };

    let mut builder = WebviewWindowBuilder::new(app, COMPANION_LABEL, WebviewUrl::External(url))
        .title("实时纪要 · 听道")
        .inner_size(DEFAULT_WIDTH, DEFAULT_HEIGHT)
        .min_inner_size(MIN_WIDTH, MIN_HEIGHT)
        .position(init_x, init_y)
        .resizable(true)
        .visible(false)
        .incognito(true)
        .skip_taskbar(true)
        .always_on_top(pinned)
        .on_navigation(|url| {
            if url.scheme() == COMPANION_SCHEME {
                let raw = url.to_string();
                std::thread::spawn(move || {
                    if let Some(app) = crate::APP_HANDLE.get() {
                        handle_url(app.clone(), raw);
                    }
                });
                return false;
            }
            true
        })
        .on_page_load(|window, payload| {
            if payload.event() == tauri::webview::PageLoadEvent::Finished && crate::is_backend_page(payload.url()) {
                let _ = window.show();
                let pinned = STATE.lock().unwrap().pinned;
                apply_companion_native_style(&window, pinned, false);
            }
        });

    #[cfg(target_os = "macos")]
    {
        builder = builder
            .title_bar_style(tauri::TitleBarStyle::Overlay)
            .hidden_title(true)
            .background_color(tauri::utils::config::Color(255, 255, 255, 255));
    }
    #[cfg(target_os = "windows")]
    {
        builder = builder.decorations(false).transparent(true).shadow(false);
    }

    SNAPPING_GUARD.store(true, Ordering::SeqCst);
    let built = builder.build();
    SNAPPING_GUARD.store(false, Ordering::SeqCst);
    if let Ok(win) = built {
        apply_companion_native_style(&win, pinned, false);
    }
}

fn detach_companion(app: &tauri::AppHandle, delta: f64) {
    let main_win = app.get_webview_window("main");
    let main_rect = main_win.as_ref().and_then(window_logical_rect);
    let work = main_win
        .as_ref()
        .and_then(monitor_work_logical)
        .unwrap_or(LogicalRect { x: 0.0, y: 0.0, w: 1440.0, h: 900.0 });

    collapse_main(app);

    let (target_x, target_y) = {
        let mut st = STATE.lock().unwrap();
        st.handle_mode = false;
        st.saved_width = DEFAULT_WIDTH;
        if let (Some(sx), Some(sy)) = (st.saved_x, st.saved_y) {
            (
                sx.clamp(work.x + SNAP_GAP, (work.x + work.w - DEFAULT_WIDTH - SNAP_GAP).max(work.x + SNAP_GAP)),
                sy.clamp(work.y + SNAP_GAP, (work.y + work.h - DEFAULT_HEIGHT - SNAP_GAP).max(work.y + SNAP_GAP)),
            )
        } else if let Some(m) = main_rect {
            let orig_w = st.expanded_orig_w.unwrap_or((m.w - delta).max(RECORDING_COMPACT_WIDTH));
            let beside = m.x + orig_w + 44.0;
            let x = beside.clamp(work.x + SNAP_GAP, (work.x + work.w - DEFAULT_WIDTH - SNAP_GAP).max(work.x + SNAP_GAP));
            let y = m.y.clamp(work.y + SNAP_GAP, (work.y + work.h - DEFAULT_HEIGHT - SNAP_GAP).max(work.y + SNAP_GAP));
            (x, y)
        } else {
            (work.x + work.w - DEFAULT_WIDTH - 24.0, work.y + 60.0)
        }
    };

    open_or_show_companion(app, target_x, target_y);
}

fn toggle_pin(app: &tauri::AppHandle, on: bool) {
    {
        let mut st = STATE.lock().unwrap();
        st.pinned = on;
    }
    if let Some(win) = app.get_webview_window(COMPANION_LABEL) {
        apply_companion_native_style(&win, on, false);
        let _ = win.eval(format!("window.tingdaoCompanion?.setPinned?.({on})"));
    }
}

fn toggle_handle(app: &tauri::AppHandle, on: bool) {
    let Some(win) = app.get_webview_window(COMPANION_LABEL) else { return };
    let Some(rect) = window_logical_rect(&win) else { return };
    let work = monitor_work_logical(&win).unwrap_or(LogicalRect { x: 0.0, y: 0.0, w: 1440.0, h: 900.0 });

    let (new_x, new_y, new_w, new_h, side) = {
        let mut st = STATE.lock().unwrap();
        if on == st.handle_mode {
            return;
        }
        st.handle_mode = on;
        if on {
            st.saved_width = rect.w.max(MIN_WIDTH);
            st.saved_height = rect.h.max(MIN_HEIGHT);
            st.saved_handle_y = Some(rect.y);
            let center_x = rect.x + rect.w * 0.5;
            let on_right = center_x >= work.x + work.w * 0.5;
            let x = if on_right {
                work.x + work.w - HANDLE_WIDTH
            } else {
                work.x
            };
            let y = (rect.y + (rect.h - HANDLE_HEIGHT) * 0.5)
                .clamp(work.y + 8.0, (work.y + work.h - HANDLE_HEIGHT - 8.0).max(work.y + 8.0));
            (x, y, HANDLE_WIDTH, HANDLE_HEIGHT, if on_right { "right" } else { "left" })
        } else {
            let expand_w = st.saved_width.max(DEFAULT_WIDTH);
            let expand_h = st.saved_height.max(DEFAULT_HEIGHT);
            let on_right = rect.x + rect.w * 0.5 >= work.x + work.w * 0.5;
            let x = if on_right {
                (work.x + work.w - expand_w - SNAP_GAP).max(work.x + SNAP_GAP)
            } else {
                work.x + SNAP_GAP
            };
            let raw_y = st
                .saved_handle_y
                .unwrap_or_else(|| rect.y - (expand_h - rect.h) * 0.5);
            let y = raw_y.clamp(work.y + SNAP_GAP, (work.y + work.h - expand_h - SNAP_GAP).max(work.y + SNAP_GAP));
            (x, y, expand_w, expand_h, if on_right { "right" } else { "left" })
        }
    };

    set_main_snap_indicator(app, None, true);
    SNAPPING_GUARD.store(true, Ordering::SeqCst);
    let _ = win.set_min_size(Some(LogicalSize::new(
        if on { HANDLE_WIDTH } else { MIN_WIDTH },
        if on { HANDLE_HEIGHT } else { MIN_HEIGHT },
    )));
    let _ = win.set_size(LogicalSize::new(new_w, new_h));
    let _ = win.set_position(LogicalPosition::new(new_x, new_y));
    SNAPPING_GUARD.store(false, Ordering::SeqCst);
    let _ = win.eval(format!("window.tingdaoCompanion?.setHandle?.({on}, '{side}')"));
}

fn persist_companion_window_async(x: f64, y: f64, edge: Option<String>) {
    let Some(port) = crate::backend_port() else { return };
    std::thread::spawn(move || {
        let payload = serde_json::json!({
            "key": "companion_window",
            "value": { "x": x, "y": y, "edge": edge }
        })
        .to_string();
        let req = format!(
            "POST /api/setting HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
            payload.len(),
            payload
        );
        let addr = SocketAddr::from(([127, 0, 0, 1], port));
        if let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_secs(2)) {
            let _ = stream.set_write_timeout(Some(Duration::from_secs(2)));
            let _ = stream.write_all(req.as_bytes());
        }
    });
}

fn maybe_snap_companion(app: &tauri::AppHandle) {
    let Some(win) = app.get_webview_window(COMPANION_LABEL) else { return };
    if STATE.lock().unwrap().handle_mode || !win.is_visible().unwrap_or(false) {
        set_main_snap_indicator(app, None, true);
        return;
    }
    let Some(rect) = window_logical_rect(&win) else { return };
    let Some(work) = monitor_work_logical(&win) else { return };
    let main_rect = app.get_webview_window("main").and_then(|w| window_logical_rect(&w));

    // 松手时若处于主窗吸附区，自动把悬浮窗重新收回主窗口内
    if detect_main_dock_zone(rect.x, rect.y, rect.w, rect.h, main_rect).is_some() {
        dock_companion_into_main(app);
        return;
    }
    set_main_snap_indicator(app, None, false);

    if let Some((nx, ny, edge)) = compute_snap_position(rect.x, rect.y, rect.w, rect.h, work, None) {
        SNAPPING_GUARD.store(true, Ordering::SeqCst);
        let _ = win.set_position(LogicalPosition::new(nx, ny));
        SNAPPING_GUARD.store(false, Ordering::SeqCst);
        let mut st = STATE.lock().unwrap();
        st.saved_x = Some(nx);
        st.saved_y = Some(ny);
        st.snapped_edge = Some(edge.clone());
        drop(st);
        persist_companion_window_async(nx, ny, Some(edge));
    } else {
        let mut st = STATE.lock().unwrap();
        st.saved_x = Some(rect.x);
        st.saved_y = Some(rect.y);
        st.snapped_edge = None;
    }
}

pub fn on_moved(app: tauri::AppHandle) {
    if SNAPPING_GUARD.load(Ordering::SeqCst) {
        return;
    }
    if let Some(until) = STATE.lock().unwrap().ignore_move_until {
        if Instant::now() < until {
            return;
        }
    }
    let app_preview = app.clone();
    let _ = app.run_on_main_thread(move || update_dock_preview(&app_preview));

    let gen = MOVE_GEN.fetch_add(1, Ordering::SeqCst) + 1;
    std::thread::spawn(move || {
        #[cfg(target_os = "macos")]
        {
            while MOVE_GEN.load(Ordering::SeqCst) == gen && is_mouse_button_down() {
                std::thread::sleep(Duration::from_millis(16));
            }
            std::thread::sleep(Duration::from_millis(24));
            if MOVE_GEN.load(Ordering::SeqCst) != gen || is_mouse_button_down() {
                return;
            }
        }
        #[cfg(not(target_os = "macos"))]
        {
            std::thread::sleep(Duration::from_millis(130));
            if MOVE_GEN.load(Ordering::SeqCst) != gen {
                return;
            }
        }
        let app_for_closure = app.clone();
        let _ = app.run_on_main_thread(move || maybe_snap_companion(&app_for_closure));
    });
}

pub fn close_companion_only(app: &tauri::AppHandle) {
    set_main_snap_indicator(app, None, true);
    if let Some(win) = app.get_webview_window(COMPANION_LABEL) {
        let _ = win.hide();
    }
    if let Some(main_win) = app.get_webview_window("main") {
        let _ = main_win.eval("window.tingdaoChain?.onCompanionClosed?.()");
    }
}

pub fn handle_url(app: tauri::AppHandle, raw_url: String) {
    let Some((action, params)) = parse_companion_url(&raw_url) else { return };
    let app_for_ui = app.clone();
    let _ = app.run_on_main_thread(move || match action.as_str() {
        "recording-compact" => {
            let on = param_bool(&params, "on", true);
            let width = param_f64(&params, "width", RECORDING_COMPACT_WIDTH);
            let height = param_f64(&params, "height", RECORDING_COMPACT_HEIGHT);
            set_recording_compact(&app_for_ui, on, width, height);
        }
        "expand" => {
            let delta = param_f64(&params, "delta", CHAIN_EXT_WIDTH);
            expand_main(&app_for_ui, delta);
        }
        "expand-go" => {
            if let Some(gen) = param_u64(&params, "gen") {
                start_pending_expand(&app_for_ui, gen);
            }
        }
        "collapse" => {
            collapse_main(&app_for_ui);
        }
        "detach" => {
            let delta = param_f64(&params, "delta", CHAIN_EXT_WIDTH);
            detach_companion(&app_for_ui, delta);
        }
        "dock" => {
            dock_companion_into_main(&app_for_ui);
        }
        "pin" => {
            let on = param_bool(&params, "on", true);
            toggle_pin(&app_for_ui, on);
        }
        "handle" => {
            let on = param_bool(&params, "on", false);
            toggle_handle(&app_for_ui, on);
        }
        "close" => {
            close_companion_only(&app_for_ui);
        }
        "focus" => {
            if let Some(win) = app_for_ui.get_webview_window(COMPANION_LABEL) {
                let _ = win.show();
                let pinned = STATE.lock().unwrap().pinned;
                apply_companion_native_style(&win, pinned, true);
            }
        }
        _ => {}
    });
}

#[cfg(test)]
mod tests {
    use super::{
        compute_expand_rect, compute_recording_bounds_rect, compute_snap_position, detect_main_dock_zone,
        parse_companion_url, LogicalRect,
    };

    #[test]
    fn parses_companion_scheme_and_query_params() {
        let (act, params) = parse_companion_url("tingdao-companion://expand?delta=288").unwrap();
        assert_eq!(act, "expand");
        assert_eq!(params, vec![("delta".to_string(), "288".to_string())]);
        assert!(parse_companion_url("http://127.0.0.1/").is_none());
    }

    #[test]
    fn recording_bounds_compacts_width_and_height_centered_and_restores_original_rect() {
        let work = LogicalRect { x: 0.0, y: 25.0, w: 1440.0, h: 875.0 };
        let orig = LogicalRect { x: 220.0, y: 120.0, w: 1000.0, h: 640.0 };
        let compact = compute_recording_bounds_rect(orig, 760.0, 552.0, work);
        assert_eq!(compact, LogicalRect { x: 340.0, y: 164.0, w: 760.0, h: 552.0 });

        let restored = compute_recording_bounds_rect(compact, 1000.0, 640.0, work);
        assert_eq!(restored, orig);
    }

    #[test]
    fn expand_preserves_left_edge_when_right_space_fits() {
        let (x, w) = compute_expand_rect(120.0, 760.0, 288.0, 0.0, 1600.0);
        assert_eq!(x, 120.0);
        assert_eq!(w, 1048.0);
    }

    #[test]
    fn expand_shifts_left_only_when_clamped_by_screen_right_edge() {
        let (x, w) = compute_expand_rect(460.0, 760.0, 288.0, 0.0, 1440.0);
        assert_eq!(w, 1048.0);
        assert_eq!(x, 384.0); // 1440 - 8 - 1048
    }

    #[test]
    fn snap_detects_screen_and_main_window_edges_within_14px_threshold() {
        let work = LogicalRect { x: 0.0, y: 25.0, w: 1440.0, h: 875.0 };
        let main = Some(LogicalRect { x: 100.0, y: 80.0, w: 900.0, h: 640.0 });

        let (lx, _, le) = compute_snap_position(12.0, 200.0, 324.0, 540.0, work, main).unwrap();
        assert_eq!(lx, 8.0);
        assert_eq!(le, "screen-left");

        let (rx, _, re) = compute_snap_position(1100.0, 200.0, 324.0, 540.0, work, main).unwrap();
        assert_eq!(rx, 1440.0 - 324.0 - 8.0);
        assert_eq!(re, "screen-right");

        let (mx, _, me) = compute_snap_position(1015.0, 200.0, 324.0, 540.0, work, main).unwrap();
        assert_eq!(mx, 1008.0);
        assert_eq!(me, "main-right");

        assert!(compute_snap_position(500.0, 200.0, 324.0, 540.0, work, main).is_none());
    }

    #[test]
    fn dock_zone_detects_main_window_left_and_right_edges_with_vertical_overlap() {
        let main = Some(LogicalRect { x: 100.0, y: 80.0, w: 900.0, h: 640.0 });
        assert_eq!(detect_main_dock_zone(1020.0, 140.0, 324.0, 540.0, main), Some("right"));
        assert_eq!(detect_main_dock_zone(950.0, 140.0, 324.0, 540.0, main), Some("right"));
        assert_eq!(detect_main_dock_zone(-200.0, 140.0, 324.0, 540.0, main), Some("left"));
        assert_eq!(detect_main_dock_zone(1120.0, 140.0, 324.0, 540.0, main), None);
        // 垂直无重叠不触发吸附
        assert_eq!(detect_main_dock_zone(1010.0, 760.0, 324.0, 200.0, main), None);
    }
}
