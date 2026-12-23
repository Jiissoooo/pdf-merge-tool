"""PDF 合并工具 —— 主窗口与应用入口。

单文件 Windows 桌面软件：添加 PDF -> 预览缩略图 -> 拖拽排序 -> 合并导出。
标题栏左上角含炫彩署名：@copyright 她们叫我涵涵姐
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import queue
import sys
import threading
import tkinter as tk
import tkinter.filedialog as filedialog
import tkinter.font as tkfont
import traceback
from typing import Optional

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)


def _resource_path(*parts: str) -> str:
    base = getattr(sys, "_MEIPASS", None)
    if base is None:
        base = os.path.dirname(_THIS_DIR)
    return os.path.join(base, *parts)


try:
    from tkinterdnd2 import TkinterDnD
except Exception:  # noqa: BLE001
    TkinterDnD = None

from PIL import Image, ImageDraw, ImageTk

import pdf_engine
import theme
import widgets
from thumbnail_grid import PageItem, ThumbnailGrid
from pdf_engine import (
    PdfError,
    PdfOpenError,
    PdfPasswordError,
    PdfSource,
    merge_pages,
    probe_document,
    render_thumbnail,
)

USER32 = ctypes.windll.user32 if os.name == "nt" else None


# ====================================================================== Win32 辅助
def _get_hwnd(root: tk.Tk) -> int:
    if USER32 is None:
        return 0
    try:
        return int(USER32.GetParent(root.winfo_id()))
    except Exception:
        return 0


def _enable_dpi_awareness() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _apply_win_style(hwnd: int, icon_path: Optional[str] = None) -> None:
    """为无边框窗口设置任务栏图标、暗色边框。"""
    if USER32 is None or not hwnd:
        return
    GWL_STYLE = -16
    GWL_EXSTYLE = -20
    WS_EX_APPWINDOW = 0x00040000
    WS_EX_TOOLWINDOW = 0x00000080
    WS_MINIMIZEBOX = 0x00020000
    WS_SYSMENU = 0x00080000
    try:
        ex = USER32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        USER32.SetWindowLongW(hwnd, GWL_EXSTYLE, (ex & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW)
        st = USER32.GetWindowLongW(hwnd, GWL_STYLE)
        USER32.SetWindowLongW(hwnd, GWL_STYLE, st | WS_MINIMIZEBOX | WS_SYSMENU)
        # 使样式修改生效（任务栏图标 / 最小化行为）
        USER32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020)  # NOSIZE|NOMOVE|NOZORDER|FRAMECHANGED
    except Exception:
        pass
    try:
        dwm = ctypes.windll.dwmapi
        pref = ctypes.c_int(2)  # DWMWCP_ROUND：系统圆角
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
        dark = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
    except Exception:
        pass
    if icon_path and os.path.exists(icon_path):
        try:
            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x10
            LR_DEFAULTSIZE = 0x40
            hicon_big = USER32.LoadImageW(None, icon_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            hicon_small = USER32.LoadImageW(None, icon_path, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
            if hicon_big:
                USER32.SendMessageW(hwnd, 0x0080, 1, hicon_big)  # WM_SETICON ICON_BIG
            if hicon_small:
                USER32.SendMessageW(hwnd, 0x0080, 0, hicon_small)  # WM_SETICON ICON_SMALL
        except Exception:
            pass


def _minimize_window(hwnd: int) -> None:
    if USER32 is None or not hwnd:
        return
    try:
        USER32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
    except Exception:
        pass


def _window_rect(hwnd: int) -> Optional[tuple[int, int, int, int]]:
    if USER32 is None or not hwnd:
        return None
    try:
        r = wt.RECT()
        if USER32.GetWindowRect(hwnd, ctypes.byref(r)):
            return r.left, r.top, r.right, r.bottom
    except Exception:
        pass
    return None


# ====================================================================== 主窗口
class App:
    TITLE_H = 48
    STATUSBAR_H = 34
    TOOLBAR_H = 60
    MIN_W, MIN_H = 920, 640

    def __init__(self, root: tk.Tk, initial_files: Optional[list[str]] = None):
        self.root = root
        self.hwnd = 0
        self._initial_files = initial_files or []
        self._sources: dict[int, PdfSource] = {}
        self._next_source_uid = 1
        self._next_item_uid = 1
        self._closing = False
        self._busy = False
        self._progress_dlg: Optional[widgets.ProgressDialog] = None
        self._merge_cancel: Optional[threading.Event] = None
        self._last_dir: Optional[str] = None

        # 渲染线程池状态
        self._queue: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self._render_queue: list[tuple[int, PageItem]] = []
        self._inflight = 0
        self._max_inflight = 4

        # 拖动状态
        self._drag_off: Optional[tuple[int, int]] = None
        self._resize: Optional[dict] = None

        self._build_ui()
        self._bind_keys()
        self._set_status("已就绪")
        self._update_buttons()
        self._drain_pump()
        self._startup_animation()
        if self._initial_files:
            self.root.after(150, lambda: self.add_files(self._initial_files))

    # ------------------------------------------------------------ 窗口
    def _setup_root(self):
        root = self.root
        root.overrideredirect(True)
        root.configure(bg=theme.COL["border"])
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        w = min(theme.P(1240), sw - 60)
        h = min(theme.P(860), sh - 100)
        self._size_w, self._size_h = w, h
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2 - theme.P(16))
        self._pos_x, self._pos_y = x, y
        root.geometry(f"{w}x{h}+{x}+{y}")
        root.title(f"{theme.APP_NAME} · {theme.TITLE_TEXT}")
        try:
            icon = _resource_path("assets", "app.ico")
            if os.path.exists(icon):
                root.iconbitmap(icon)
        except Exception:
            pass

    def _build_ui(self):
        self._setup_root()
        outer = tk.Frame(self.root, bg=theme.COL["bg"], bd=0, highlightthickness=0)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        self._outer = outer

        # ---------- 标题栏 ----------
        tb = tk.Frame(outer, bg=theme.COL["title_bg"], height=theme.P(self.TITLE_H))
        tb.pack(fill="x", side="top")
        tb.pack_propagate(False)
        self._titlebar = tb
        tk.Frame(tb, bg="#1D2342", height=1).pack(fill="x", side="top")

        left = tk.Frame(tb, bg=theme.COL["title_bg"])
        left.pack(side="left", padx=(theme.P(14), 0), fill="y")
        self._logo_photo = ImageTk.PhotoImage(theme.logo_image(theme.P(24)))
        self._logo_lbl = tk.Label(left, image=self._logo_photo, bg=theme.COL["title_bg"], bd=0, highlightthickness=0)
        self._logo_lbl.pack(side="left")

        self._sign_frames = theme.build_rainbow_frames(theme.TITLE_TEXT, theme.P(17), frames=30)
        self._sign_photos = [ImageTk.PhotoImage(f) for f in self._sign_frames]
        self._sign_lbl = tk.Label(left, image=self._sign_photos[0], bg=theme.COL["title_bg"], bd=0, highlightthickness=0)
        self._sign_lbl.pack(side="left", padx=(theme.P(8), 0), pady=(theme.P(2), 0))
        self._sign_idx = 0

        self._subtitle_lbl = tk.Label(
            left, text="· PDF 合并工具", bg=theme.COL["title_bg"], fg=theme.COL["muted"], font=theme.tk_font(11.5)
        )
        self._subtitle_lbl.pack(side="left", padx=(theme.P(8), 0), pady=(theme.P(4), 0))

        right = tk.Frame(tb, bg=theme.COL["title_bg"])
        right.pack(side="right", padx=(0, theme.P(10)), fill="y")
        self._win_photos: dict[tuple[str, str], ImageTk.PhotoImage] = {}
        self._title_right = right
        self._min_btn = self._make_win_button(right, "min", self.minimize)
        self._min_btn.pack(side="left", padx=(0, theme.P(4)), pady=(theme.P(1), 0))
        self._close_btn = self._make_win_button(right, "close", self.close)
        self._close_btn.pack(side="left", pady=(theme.P(1), 0))

        for w in (tb, left, self._logo_lbl, self._sign_lbl, self._subtitle_lbl):
            w.bind("<ButtonPress-1>", self._title_press)
            w.bind("<B1-Motion>", self._title_drag)
            w.bind("<ButtonRelease-1>", self._title_release)
            w.bind("<Double-Button-1>", self._title_double_click)

        # ---------- 工具栏 ----------
        toolbar = tk.Frame(outer, bg=theme.COL["bg"], height=theme.P(self.TOOLBAR_H))
        toolbar.pack(fill="x", side="top")
        toolbar.pack_propagate(False)
        self._toolbar = toolbar

        tb_left = tk.Frame(toolbar, bg=theme.COL["bg"])
        tb_left.pack(side="left", padx=(theme.P(16), 0), pady=theme.P(11))
        self.btn_add = widgets.ImageButton(
            tb_left, "＋ 添加 PDF", self.open_file_dialog, style="primary", height=38, font_size=13.5, min_width=126, padx=18
        )
        self.btn_add.pack(side="left")
        self.btn_reverse = widgets.ImageButton(
            tb_left, "反转顺序", self.reverse_order, style="ghost", height=38, font_size=12.5, min_width=104, padx=16
        )
        self.btn_reverse.pack(side="left", padx=(theme.P(10), 0))
        self.btn_delete = widgets.ImageButton(
            tb_left, "删除所选", self.delete_selected, style="danger", height=38, font_size=12.5, min_width=98, padx=16
        )
        self.btn_delete.pack(side="left", padx=(theme.P(10), 0))
        self.btn_clear = widgets.ImageButton(
            tb_left, "清空", self.clear_all, style="ghost", height=38, font_size=12.5, min_width=74, padx=16
        )
        self.btn_clear.pack(side="left", padx=(theme.P(10), 0))

        tb_right = tk.Frame(toolbar, bg=theme.COL["bg"])
        tb_right.pack(side="right", padx=(0, theme.P(16)), pady=theme.P(11))
        self.btn_merge = widgets.ImageButton(
            tb_right, "合并并保存…", self.start_merge, style="primary", height=38, font_size=13.5, min_width=140, padx=20
        )
        self.btn_merge.pack(side="right")

        # ---------- 缩略图区域 ----------
        self._grid = ThumbnailGrid(
            outer,
            on_selection_change=self._on_selection_change,
            on_order_change=self._on_order_change,
            on_open_file=self._on_open_file,
            on_drop_files=lambda files: self.add_files(files),
            on_delete_key=self.delete_selected,
            on_select_all=self._grid_select_all,
            on_visible_change=self._on_visible_change,
        )
        self._grid.pack(fill="both", expand=True, side="top")

        tk.Frame(outer, bg=theme.COL["divider"], height=1).pack(fill="x", side="top")

        # ---------- 状态栏 ----------
        sb = tk.Frame(outer, bg=theme.COL["status_bg"], height=theme.P(self.STATUSBAR_H))
        sb.pack(fill="x", side="bottom")
        sb.pack_propagate(False)
        self._statusbar = sb

        self._status_dot = tk.Label(sb, bg=theme.COL["status_bg"], bd=0)
        self._status_dot.pack(side="left", padx=(theme.P(14), theme.P(6)))
        self._status_lbl = tk.Label(
            sb, text="已就绪", bg=theme.COL["status_bg"], fg=theme.COL["muted"], font=theme.tk_font(11.5), anchor="w"
        )
        self._status_lbl.pack(side="left")
        self._hint_lbl = tk.Label(
            sb,
            text="拖入 PDF 文件即可添加 · 拖拽缩略图调整顺序 · Ctrl+A 全选 · Delete 删除",
            bg=theme.COL["status_bg"],
            fg=theme.COL["dim"],
            font=theme.tk_font(11),
        )
        self._hint_lbl.pack(side="right", padx=(0, theme.P(14)))

        self._grip_photo = ImageTk.PhotoImage(theme.grip_image(theme.P(14)))
        self._grip_lbl = tk.Label(sb, image=self._grip_photo, bg=theme.COL["status_bg"], bd=0, cursor="size_nw_se")
        self._grip_lbl.pack(side="right", padx=(0, theme.P(8)))
        self._grip_lbl.bind("<ButtonPress-1>", lambda e: self._start_resize(e, "se"))
        self._grip_lbl.bind("<B1-Motion>", self._do_resize)
        self._grip_lbl.bind("<ButtonRelease-1>", self._end_resize)

        self._build_grips()

    def _build_grips(self):
        """窗口边缘的热区，用于拖拽调整大小。"""
        thick = theme.P(5)
        cs = theme.P(12)
        specs = [
            ("n", 0.0, 0.0, "n", 1, thick),
            ("s", 0.0, 1.0, "s", 1, thick),
            ("w", 0.0, 0.0, "w", thick, 1),
            ("e", 1.0, 0.0, "e", thick, 1),
            ("nw", 0.0, 0.0, "nw", cs, cs),
            ("ne", 1.0, 0.0, "ne", cs, cs),
            ("sw", 0.0, 1.0, "sw", cs, cs),
            ("se", 1.0, 1.0, "se", cs, cs),
        ]
        skin = theme.COL["bg"]
        for edge, rx, ry, anchor, gw, gh in specs:
            f = tk.Frame(self.root, bg=skin)
            if anchor in ("n", "s"):
                f.place(relx=0, rely=ry, anchor=anchor, relwidth=1, height=gh)
            elif anchor in ("w", "e"):
                f.place(relx=rx, rely=0, anchor=anchor, relheight=1, width=gw)
            else:
                f.place(relx=rx, rely=ry, anchor=anchor, width=gw, height=gh)
                # 角落用外层边框色
                f.configure(bg=theme.COL["border"] if edge == "se" else theme.COL["bg"])
            if edge in ("n", "s"):
                f.configure(cursor="size_ns")
            elif edge in ("w", "e"):
                f.configure(cursor="size_we")
            elif edge in ("nw", "se"):
                f.configure(cursor="size_nw_se")
            else:
                f.configure(cursor="size_ne_sw")
            f.bind("<ButtonPress-1>", lambda e, n=edge: self._start_resize(e, n))
            f.bind("<B1-Motion>", self._do_resize)
            f.bind("<ButtonRelease-1>", self._end_resize)
            f.lift()

    def _start_resize(self, event, edge: str):
        r = _window_rect(self.hwnd)
        if r is None:
            x = self.root.winfo_rootx()
            y = self.root.winfo_rooty()
            r = (x, y, x + self.root.winfo_width(), y + self.root.winfo_height())
        self._resize = {
            "edge": edge,
            "sx": event.x_root,
            "sy": event.y_root,
            "x": r[0],
            "y": r[1],
            "w": r[2] - r[0],
            "h": r[3] - r[1],
        }

    def _do_resize(self, event):
        rs = self._resize
        if not rs:
            return
        dx = event.x_root - rs["sx"]
        dy = event.y_root - rs["sy"]
        x, y, w, h = rs["x"], rs["y"], rs["w"], rs["h"]
        edge = rs["edge"]
        min_w, min_h = theme.P(self.MIN_W), theme.P(self.MIN_H)
        if "e" in edge:
            w = max(min_w, w + dx)
        if "s" in edge:
            h = max(min_h, h + dy)
        if "w" in edge:
            nw = max(min_w, w - dx)
            x = x + (w - nw)
            w = nw
        if "n" in edge:
            nh = max(min_h, h - dy)
            y = y + (h - nh)
            h = nh
        self._pos_x, self._pos_y, self._size_w, self._size_h = x, y, w, h
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def _end_resize(self, _event):
        self._resize = None

    def _make_win_button(self, parent, kind: str, command) -> tk.Label:
        lbl = tk.Label(parent, bd=0, highlightthickness=0, bg=theme.COL["title_bg"], cursor="hand2")
        normal = self._win_photo(kind, "normal")
        lbl.configure(image=normal)

        def on_enter(_e):
            lbl.configure(image=self._win_photo(kind, "hover"))

        def on_leave(_e):
            lbl.configure(image=normal)

        def on_press(_e):
            lbl.configure(image=self._win_photo(kind, "pressed"))

        def on_release(e):
            lbl.configure(image=self._win_photo(kind, "hover"))
            if 0 <= e.x <= lbl.winfo_width() and 0 <= e.y <= lbl.winfo_height():
                command()

        lbl.bind("<Enter>", on_enter)
        lbl.bind("<Leave>", on_leave)
        lbl.bind("<ButtonPress-1>", on_press)
        lbl.bind("<ButtonRelease-1>", on_release)
        return lbl

    def _win_photo(self, kind: str, state: str) -> ImageTk.PhotoImage:
        key = (kind, state)
        photo = self._win_photos.get(key)
        if photo is None:
            photo = ImageTk.PhotoImage(theme.render_win_button(kind, state))
            self._win_photos[key] = photo
        return photo

    # ------------------------------------------------------------ 标题栏交互
    def _title_press(self, event):
        self._drag_off = (event.x_root - self.root.winfo_rootx(), event.y_root - self.root.winfo_rooty())

    def _title_drag(self, event):
        off = self._drag_off
        if off is None:
            return
        x = event.x_root - off[0]
        y = event.y_root - off[1]
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = max(-self._size_w + theme.P(160), min(sw - theme.P(160), x))
        y = max(0, min(sh - theme.P(70), y))
        self._pos_x, self._pos_y = x, y
        self.root.geometry(f"+{x}+{y}")

    def _title_release(self, _event):
        self._drag_off = None

    def _title_double_click(self, _event):
        self.toggle_maximize()

    def _zoom_state(self) -> bool:
        if not self.hwnd or USER32 is None:
            return False
        try:
            return bool(USER32.IsZoomed(self.hwnd))
        except Exception:
            return False

    def toggle_maximize(self):
        if self.hwnd and USER32 is not None:
            try:
                if self._zoom_state():
                    USER32.ShowWindow(self.hwnd, 9)  # SW_RESTORE
                else:
                    USER32.ShowWindow(self.hwnd, 3)  # SW_MAXIMIZE
            except Exception:
                pass

    # ------------------------------------------------------------ 窗口控制
    def minimize(self):
        _minimize_window(self.hwnd)

    def close(self):
        if self._closing:
            return
        if self._busy:
            idx = widgets.show_message(
                self.root,
                "正在合并",
                "当前正在合并 PDF，确定要退出吗？",
                kind="warn",
                buttons=("退出", "继续合并"),
                default=1,
                cancel_index=0,
                danger=True,
            )
            if idx != 0:
                return
            if self._merge_cancel is not None:
                self._merge_cancel.set()
        self._closing = True
        try:
            self.root.destroy()
        except Exception:
            pass

    # ------------------------------------------------------------ 键盘
    def _bind_keys(self):
        r = self.root
        r.bind("<Control-o>", lambda e: self.open_file_dialog())
        r.bind("<Control-O>", lambda e: self.open_file_dialog())
        r.bind("<Control-s>", lambda e: self.start_merge())
        r.bind("<Control-S>", lambda e: self.start_merge())
        r.bind("<Escape>", self._on_escape)
        self._grid.canvas.bind("<Escape>", self._on_escape)
        r.bind_all("<Control-a>", lambda e: (self._grid_select_all(), "break")[1])
        r.bind_all("<Control-A>", lambda e: (self._grid_select_all(), "break")[1])
        r.bind_all("<Delete>", self._on_delete_key_global)

    def _on_escape(self, _e=None):
        if self._grid._drag is not None:
            self._grid.cancel_drag()
        elif self._grid.selected:
            self._grid.clear_selection()

    def _on_delete_key_global(self, _event):
        try:
            focus = self.root.focus_get()
        except Exception:
            focus = None
        if isinstance(focus, (tk.Entry, tk.Text)):
            return
        if self._busy:
            return
        self.delete_selected()

    def _grid_select_all(self):
        if self._busy or not self._grid.items:
            return
        self._grid.select_all()

    # ------------------------------------------------------------ 文件添加
    def open_file_dialog(self):
        if self._busy or self._closing:
            return
        try:
            paths = filedialog.askopenfilenames(
                parent=self.root,
                title="选择要合并的 PDF 文件",
                filetypes=[("PDF 文件", "*.pdf"), ("所有文件", "*.*")],
            )
        except Exception:
            return
        if paths:
            self.add_files(list(paths))

    def add_files(self, paths: list[str]):
        if self._busy or self._closing:
            return
        cleaned: list[str] = []
        for p in paths:
            p = str(p).strip().strip('"')
            if not p:
                continue
            if os.path.isdir(p):
                try:
                    for name in sorted(os.listdir(p)):
                        fp = os.path.join(p, name)
                        if pdf_engine.is_pdf_file(fp):
                            cleaned.append(fp)
                except OSError:
                    continue
            else:
                cleaned.append(p)
        if not cleaned:
            return
        non_pdf = [p for p in cleaned if not p.lower().endswith(".pdf")]
        pdfs = [p for p in cleaned if p.lower().endswith(".pdf")]
        errors: list[str] = []
        added_pages = 0
        added_files = 0
        for p in pdfs:
            if not os.path.isfile(p):
                errors.append(f"{os.path.basename(p)}：文件不存在")
                continue
            try:
                src = self._open_source_with_prompt(p)
            except PdfOpenError as exc:
                errors.append(f"{os.path.basename(p)}：{exc}")
                continue
            if src is None:
                continue
            uid = self._next_source_uid
            self._next_source_uid += 1
            src.uid = uid
            self._sources[uid] = src
            new_items = []
            for page_idx in range(src.page_count):
                item = PageItem(
                    uid=self._next_item_uid,
                    source_uid=uid,
                    file_name=src.name,
                    source_path=src.path,
                    page_index=page_idx,
                )
                self._next_item_uid += 1
                new_items.append(item)
            self._grid.items.extend(new_items)
            self._render_queue.extend((uid, it) for it in new_items)
            added_pages += len(new_items)
            added_files += 1
        if added_files:
            self._grid.selected.clear()
            self._grid._anchor = None
            self._grid.full_refresh()
            self._update_buttons()
            self._set_status(
                f"已添加 {added_files} 个文件，共 {added_pages} 页；当前列表共 {len(self._grid.items)} 页", "ok"
            )
        if non_pdf or errors:
            msg_lines = []
            if non_pdf:
                msg_lines.append("以下文件不是 PDF，已忽略：\n" + "\n".join(os.path.basename(p) for p in non_pdf))
            if errors:
                msg_lines.append("以下文件无法打开：\n" + "\n".join(errors))
            widgets.show_message(
                self.root,
                "部分文件未添加",
                "\n\n".join(msg_lines),
                kind="warn" if added_files else "error",
            )
            if not added_files:
                self._set_status("没有添加任何页面", "warn")

    def _open_source_with_prompt(self, path: str) -> Optional[PdfSource]:
        """打开 PDF；如已加密则弹窗输入密码。返回 None 表示用户取消。"""
        password: Optional[str] = None
        first = True
        attempts = 0
        while True:
            try:
                return probe_document(path, password)
            except PdfPasswordError as exc:
                if str(exc) != "PASSWORD_REQUIRED":
                    first = False
                if attempts >= 5:
                    widgets.show_message(self.root, "无法打开", f"{os.path.basename(path)}：密码错误次数过多。", kind="error")
                    return None
                pwd = widgets.ask_password(self.root, os.path.basename(path), first=first)
                if pwd is None:
                    return None
                password = pwd
                first = False
                attempts += 1

    # ------------------------------------------------------------ 缩略图渲染线程池
    def _render_task(self):
        try:
            if not self._render_queue:
                return
            source_uid, item = self._render_queue.pop(0)
            src = self._sources.get(source_uid)
            if src is None:
                return
            doc = src.open_doc()
            try:
                tw, th = theme.thumb_box_size()
                ss = 2 if theme.get_scale() <= 1.3 else 1
                thumb = render_thumbnail(doc, item.page_index, tw * ss, th * ss)
                if ss != 1:
                    thumb = thumb.resize((max(1, thumb.width // ss), max(1, thumb.height // ss)), Image.LANCZOS)
            finally:
                doc.close()
            self._queue.put(("thumb", (item.uid, thumb)))
        except Exception as exc:  # noqa: BLE001
            self._queue.put(("thumb_err", (item.uid, str(exc))))
        finally:
            self._queue.put(("task_end", None))

    def _spawn_render_tasks(self):
        while self._render_queue and self._inflight < self._max_inflight:
            self._inflight += 1
            threading.Thread(target=self._render_task, daemon=True).start()

    def _drain_pump(self):
        if self._closing:
            return
        try:
            while True:
                try:
                    kind, payload = self._queue.get_nowait()
                except queue.Empty:
                    break
                if kind == "thumb":
                    uid, thumb = payload  # type: ignore[misc]
                    item = self._find_item(uid)
                    if item is not None:
                        item.thumb = thumb
                        item.error = None
                        self._grid.refresh_item(uid)
                elif kind == "thumb_err":
                    uid, err = payload  # type: ignore[misc]
                    item = self._find_item(uid)
                    if item is not None:
                        item.error = err
                        self._grid.refresh_item(uid)
                elif kind == "task_end":
                    self._inflight = max(0, self._inflight - 1)
                elif kind == "merge_progress":
                    done, total = payload  # type: ignore[misc]
                    if self._progress_dlg is not None:
                        self._progress_dlg.set_progress(done, total)
                elif kind == "merge_done":
                    self._on_merge_done(payload)  # type: ignore[arg-type]
                elif kind == "merge_error":
                    self._on_merge_error(payload)  # type: ignore[arg-type]
        except Exception:
            traceback.print_exc()
        try:
            self._spawn_render_tasks()
            self.root.after(28, self._drain_pump)
        except tk.TclError:
            pass

    def _find_item(self, uid: int) -> Optional[PageItem]:
        for it in self._grid.items:
            if it.uid == uid:
                return it
        return None

    def _on_visible_change(self, indices: list[int]):
        """可见卡片变化：优先渲染当前可见页。"""
        if not self._render_queue:
            return
        items = self._grid.items
        visible_uids = {items[i].uid for i in indices if 0 <= i < len(items)}
        if not visible_uids:
            return
        front = [q for q in self._render_queue if q[1].uid in visible_uids]
        if not front:
            return
        back = [q for q in self._render_queue if q[1].uid not in visible_uids]
        self._render_queue = front + back

    # ------------------------------------------------------------ 选择/顺序
    def _on_selection_change(self):
        self._update_buttons()
        sel = len(self._grid.selected)
        total = len(self._grid.items)
        if total == 0:
            self._set_status("已就绪")
        elif sel == 0:
            self._set_status(f"共 {total} 页 · 未选择")
        else:
            self._set_status(f"共 {total} 页 · 已选择 {sel} 页")

    def _on_order_change(self):
        self._update_buttons()

    def _on_open_file(self, path: str):
        try:
            if os.path.isfile(path):
                os.startfile(path)  # type: ignore[attr-defined]
        except Exception:
            pass

    # ------------------------------------------------------------ 工具栏动作
    def reverse_order(self):
        if self._busy or len(self._grid.items) < 2:
            return
        sel_uids = set(self._grid.selected)
        self._grid.items.reverse()
        self._grid.selected = {it.uid for it in self._grid.items if it.uid in sel_uids}
        idxs = [i for i, it in enumerate(self._grid.items) if it.uid in sel_uids]
        self._grid._anchor = idxs[0] if idxs else None
        self._grid._cursor = idxs[0] if idxs else 0
        self._grid.rebuild_orders()
        self._on_order_change()
        self._set_status("已反转页面顺序")

    def delete_selected(self):
        if self._busy:
            return
        indices = self._grid.selected_indices()
        if not indices:
            return
        uids = {self._grid.items[i].uid for i in indices}
        first = indices[0]
        self._grid.items = [it for it in self._grid.items if it.uid not in uids]
        self._grid.selected = set()
        self._grid._anchor = None
        self._grid._cursor = min(first, max(0, len(self._grid.items) - 1))
        self._render_queue = [q for q in self._render_queue if q[1].uid not in uids]
        self._grid.full_refresh(keep_scroll=False)
        self._update_buttons()
        self._set_status(f"已删除 {len(indices)} 页；当前共 {len(self._grid.items)} 页")

    def clear_all(self):
        if self._busy or not self._grid.items:
            return
        if not widgets.ask_confirm(
            self.root, "清空列表", "确定要清空当前所有 PDF 页面吗？", ok_text="清空", danger=True
        ):
            return
        self._grid.items.clear()
        self._grid.selected.clear()
        self._grid._anchor = None
        self._grid._cursor = 0
        self._render_queue.clear()
        self._sources.clear()
        self._grid.full_refresh(keep_scroll=False)
        self._update_buttons()
        self._set_status("已清空列表")

    def _update_buttons(self):
        if not hasattr(self, "btn_merge"):
            return
        has_items = len(self._grid.items) > 0
        has_sel = len(self._grid.selected) > 0
        busy = self._busy
        self.btn_add.set_enabled(not busy)
        self.btn_reverse.set_enabled(has_items and len(self._grid.items) >= 2 and not busy)
        self.btn_delete.set_enabled(has_sel and not busy)
        self.btn_clear.set_enabled(has_items and not busy)
        self.btn_merge.set_enabled(has_items and not busy)

    def _set_status(self, text: str, tone: str = "idle"):
        colors = {
            "idle": theme.COL["muted"],
            "ok": theme.COL["success"],
            "warn": "#FFB454",
            "error": theme.COL["danger"],
            "busy": theme.COL["accent_2"],
        }
        color = colors.get(tone, colors["idle"])
        d = theme.P(16)
        img = Image.new("RGBA", (d, d), (0, 0, 0, 0))
        dr = ImageDraw.Draw(img)
        m = theme.P(4)
        dr.ellipse((m, m, d - m, d - m), fill=color)
        photo = ImageTk.PhotoImage(img)
        try:
            self._status_lbl.configure(text=text, fg=theme.COL["text"] if tone != "idle" else theme.COL["muted"])
            self._status_dot.configure(image=photo)
            self._status_dot.image = photo  # type: ignore[attr-defined]
        except (tk.TclError, AttributeError):
            pass

    # ------------------------------------------------------------ 合并
    def start_merge(self):
        if self._busy or self._closing:
            return
        if not self._grid.items:
            return
        loading = sum(1 for it in self._grid.items if it.thumb is None and not it.error)
        if loading > 0:
            self._set_status(f"正在等待缩略图加载…（剩余 {loading} 页）", "busy")
        out_path = self._ask_save_path()
        if not out_path:
            return
        items = [(self._sources[it.source_uid], it.page_index) for it in self._grid.items if it.source_uid in self._sources]
        if not items:
            return
        self._busy = True
        self._merge_cancel = threading.Event()
        self._update_buttons()
        self._set_status("正在合并…", "busy")
        self._progress_dlg = widgets.ProgressDialog(
            self.root,
            "正在合并",
            f"正在把 {len(items)} 页合并为：\n{os.path.basename(out_path)}",
            self._cancel_merge,
        )
        self._progress_dlg.show_noblock()
        threading.Thread(target=self._merge_worker, args=(items, out_path), daemon=True).start()

    def _cancel_merge(self):
        if self._merge_cancel is not None:
            self._merge_cancel.set()

    def _merge_worker(self, items, out_path):
        def on_progress(done, total):
            self._queue.put(("merge_progress", (done, total)))

        try:
            n = merge_pages(items, out_path, progress=on_progress, cancelled=self._merge_cancel.is_set)
            self._queue.put(("merge_done", (out_path, n)))
        except PdfError as exc:
            self._queue.put(("merge_error", (str(exc), "已取消" if self._merge_cancel.is_set() else "error")))
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self._queue.put(("merge_error", (f"未知错误：{exc}", "error")))

    def _on_merge_done(self, payload):
        out_path, n = payload
        self._finish_merge_dialog()
        self._busy = False
        self._update_buttons()
        self._set_status(f"合并完成：共 {n} 页 → {os.path.basename(out_path)}", "ok")
        while True:
            idx = widgets.show_message(
                self.root,
                "合并完成",
                f"已成功合并 {n} 页！\n\n保存位置：\n{out_path}",
                kind="success",
                buttons=("打开文件", "打开所在文件夹", "完成"),
                default=2,
                cancel_index=2,
            )
            if idx == 0:
                self._on_open_file(out_path)
                continue
            if idx == 1:
                try:
                    os.startfile(os.path.dirname(out_path))  # type: ignore[attr-defined]
                except Exception:
                    pass
                continue
            break

    def _on_merge_error(self, payload):
        message, kind = payload
        self._finish_merge_dialog()
        self._busy = False
        self._update_buttons()
        if kind == "已取消":
            self._set_status("已取消合并", "warn")
            return
        self._set_status("合并失败", "error")
        widgets.show_message(self.root, "合并失败", message, kind="error")

    def _finish_merge_dialog(self):
        dlg = self._progress_dlg
        if dlg is not None:
            try:
                dlg.finish()
            except Exception:
                pass
            self._progress_dlg = None

    def _ask_save_path(self) -> Optional[str]:
        default_name = "合并结果.pdf"
        if self._grid.items:
            base = os.path.splitext(self._grid.items[0].file_name)[0]
            if base:
                default_name = f"{base}_合并.pdf"
        last_dir = self._last_dir or os.path.expanduser("~")
        try:
            path = filedialog.asksaveasfilename(
                parent=self.root,
                title="保存合并后的 PDF",
                defaultextension=".pdf",
                initialfile=default_name,
                initialdir=last_dir,
                filetypes=[("PDF 文件", "*.pdf")],
            )
        except Exception:
            return None
        if not path:
            return None
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        self._last_dir = os.path.dirname(path)
        try:
            out_norm = os.path.normcase(os.path.abspath(path))
            for src in self._sources.values():
                if os.path.normcase(os.path.abspath(src.path)) == out_norm:
                    widgets.show_message(
                        self.root, "无法保存", "输出文件不能覆盖正在合并的输入 PDF，请更换文件名。", kind="error"
                    )
                    return None
        except Exception:
            pass
        return path

    # ------------------------------------------------------------ 动画
    def _startup_animation(self):
        if not self._sign_photos:
            return
        interval = 55
        n = len(self._sign_photos)

        def tick():
            if self._closing:
                return
            self._sign_idx = (self._sign_idx + 1) % n
            try:
                self._sign_lbl.configure(image=self._sign_photos[self._sign_idx])
                self.root.after(interval, tick)
            except tk.TclError:
                return

        self.root.after(interval, tick)


# ====================================================================== 入口
def _extract_cli_files(argv: list[str]) -> list[str]:
    out = []
    for a in argv[1:]:
        a = a.strip().strip('"')
        if a and os.path.isfile(a) and a.lower().endswith(".pdf"):
            out.append(a)
    return out


def _select_font_family(root: tk.Tk) -> str:
    try:
        families = set(tkfont.families(root))
    except Exception:
        return ""
    for name in ("Microsoft YaHei UI", "微软雅黑", "Microsoft YaHei"):
        if name in families:
            return name
    return ""


def main() -> None:
    _enable_dpi_awareness()
    root_cls = TkinterDnD.Tk if TkinterDnD is not None else tk.Tk
    root = root_cls()
    try:
        root.withdraw()
    except Exception:
        pass

    fam = _select_font_family(root)
    if fam:
        theme.set_tk_family(fam)
    try:
        dpi = float(root.winfo_fpixels("1i"))
    except Exception:
        dpi = 96.0
    theme.set_scale(max(0.85, min(1.6, dpi / 96.0)))

    icon_path = _resource_path("assets", "app.ico")
    app = App(root, initial_files=_extract_cli_files(sys.argv))
    try:
        root.update_idletasks()
        root.deiconify()
        root.update_idletasks()
        app.hwnd = _get_hwnd(root)
        _apply_win_style(app.hwnd, icon_path if os.path.exists(icon_path) else None)
        root.lift()
        root.focus_force()
        root.update_idletasks()
    except Exception:
        traceback.print_exc()

    # 未处理的异常：弹出提示，避免界面静默失效
    def report_callback_exception(exc, val, tb):
        traceback.print_exception(exc, val, tb)
        try:
            widgets.show_message(root, "出现错误", f"程序遇到一个问题：\n{val}", kind="error")
        except Exception:
            pass

    root.report_callback_exception = report_callback_exception  # type: ignore[assignment]

    try:
        root.mainloop()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
