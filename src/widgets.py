"""通用控件：图片按钮、细滚动条、模态对话框、进度对话框、提示框。"""
from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional, Sequence

from PIL import Image, ImageDraw, ImageTk

import theme


def pil_to_tk(img: Image.Image) -> ImageTk.PhotoImage:
    return ImageTk.PhotoImage(img)


def button_width(text: str, font_size: float, *, padx: float = 26, min_width: float = 0) -> int:
    f = theme.font(theme.P(font_size), True)
    w = theme.text_width(text, f) + theme.P(padx) * 2
    return int(max(theme.P(min_width), round(w)))


class ImageButton(tk.Label):
    """用 Pillow 渲染的图片按钮（非原生，支持悬停/按下/禁用）。"""

    def __init__(
        self,
        master,
        text: str,
        command: Optional[Callable[[], None]] = None,
        *,
        style: str = "primary",
        height: float = 36,
        font_size: float = 13,
        bold: bool = True,
        radius: float = 10,
        min_width: float = 0,
        padx: float = 26,
        width: Optional[int] = None,
        bg: Optional[str] = None,
    ):
        bg = bg or master.cget("bg")
        super().__init__(master, bd=0, highlightthickness=0, bg=bg, cursor="hand2")
        self._text = text
        self._command = command
        self._style = style
        self._height = height
        self._font_size = font_size
        self._bold = bold
        self._radius = radius
        self._min_width = min_width
        self._padx = padx
        self._enabled = True
        self._hover = False
        self._pressed = False
        self._photo: Optional[ImageTk.PhotoImage] = None
        self._bw = width or button_width(text, font_size, padx=padx, min_width=min_width)
        self._bh = theme.P(height)
        self._render()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    @property
    def enabled(self) -> bool:
        return self._enabled

    def _render(self) -> None:
        if not self._enabled:
            state = "disabled"
        elif self._pressed:
            state = "pressed"
        elif self._hover:
            state = "hover"
        else:
            state = "normal"
        img = theme.render_button(
            self._text, self._bw, self._bh, self._style, state, self._font_size, self._bold, self._radius
        )
        self._photo = pil_to_tk(img)
        self.configure(image=self._photo)

    def _on_enter(self, _e=None):
        self._hover = True
        self._render()

    def _on_leave(self, _e=None):
        self._hover = False
        self._pressed = False
        self._render()

    def _on_press(self, _e=None):
        if not self._enabled:
            return
        self._pressed = True
        self._render()

    def _on_release(self, e=None):
        was_pressed = self._pressed
        self._pressed = False
        self._render()
        if not self._enabled or not was_pressed:
            return
        if e is not None:
            try:
                if not (0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height()):
                    return
            except Exception:
                pass
        if self._command:
            self._command()

    def set_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._enabled:
            return
        self._enabled = enabled
        self._hover = False
        self._pressed = False
        try:
            self.configure(cursor="hand2" if enabled else "arrow")
        except Exception:
            pass
        self._render()

    def set_text(self, text: str, *, width: Optional[int] = None, min_width: Optional[float] = None) -> None:
        self._text = text
        if width is not None:
            self._bw = width
        elif min_width is not None:
            self._min_width = min_width
            self._bw = button_width(text, self._font_size, padx=self._padx, min_width=min_width)
        else:
            self._bw = button_width(text, self._font_size, padx=self._padx, min_width=self._min_width)
        self._render()


class SlimScrollbar(tk.Canvas):
    """细长的自绘滚动条（无轨道，悬停高亮，可拖动）。"""

    def __init__(self, master, command: Callable[..., None], *, width: float = 10):
        self._bar_w = theme.P(width)
        super().__init__(
            master,
            width=theme.P(6) + theme.P(4),
            bg=theme.COL["bg"],
            bd=0,
            highlightthickness=0,
        )
        self.command = command
        self._first = 0.0
        self._last = 1.0
        self._hover = False
        self._drag_off: Optional[float] = None
        self._photo = None
        self.bind("<Configure>", lambda e: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_motion)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set(self, first, last):
        try:
            self._first = float(first)
            self._last = float(last)
        except Exception:
            return
        self._redraw()

    def _thumb_geom(self):
        h = self.winfo_height()
        pad = theme.P(2)
        avail = max(1, h - 2 * pad)
        frac = max(0.0, min(1.0, self._last - self._first))
        if frac <= 1e-9:
            return pad, 0, avail, avail
        thumb_h = max(theme.P(34), int(avail * frac))
        thumb_h = min(avail, thumb_h)
        denom = max(1e-9, 1.0 - frac)
        y = pad + int((avail - thumb_h) * max(0.0, min(1.0, self._first / denom)))
        return pad, y, avail, thumb_h

    def _redraw(self):
        try:
            self.delete("all")
        except tk.TclError:
            return
        h = self.winfo_height()
        if h <= 2:
            return
        frac = self._last - self._first
        if frac >= 0.999:
            return
        pad, y, avail, thumb_h = self._thumb_geom()
        w = theme.P(6)
        img = theme.scrollbar_thumb(w, thumb_h, active=self._hover or self._drag_off is not None)
        self._photo = ImageTk.PhotoImage(img)
        x = (self.winfo_width() - w) // 2
        self.create_image(x, y, image=self._photo, anchor="nw")

    def _on_enter(self, _e=None):
        self._hover = True
        self._redraw()

    def _on_leave(self, _e=None):
        self._hover = False
        self._redraw()

    def _fraction(self) -> float:
        return max(1e-9, 1.0 - (self._last - self._first))

    def _on_press(self, e):
        frac = self._last - self._first
        if frac >= 0.999:
            return
        pad, y, avail, thumb_h = self._thumb_geom()
        if y <= e.y <= y + thumb_h:
            self._drag_off = e.y - y
        else:
            self._drag_off = thumb_h / 2.0
            first = (e.y - self._drag_off - pad) / max(1, avail)
            first = max(0.0, min(self._last - self._first, first))
            try:
                self.command("moveto", first)
            except Exception:
                pass
        self._redraw()

    def _on_motion(self, e):
        if self._drag_off is None:
            return
        frac = self._last - self._first
        pad, _y, avail, _th = self._thumb_geom()
        first = (e.y - self._drag_off - pad) / max(1, avail)
        first = max(0.0, min(1.0 - frac, first))
        try:
            self.command("moveto", first)
        except Exception:
            pass
        self._redraw()

    def _on_release(self, _e=None):
        self._drag_off = None
        self._redraw()


class ModalDialog(tk.Toplevel):
    """无系统边框的模态对话框基类（带简单标题栏，可拖动）。"""

    def __init__(self, parent, title: str, *, width: float = 430, closable: bool = True):
        super().__init__(parent)
        self.withdraw()
        self.overrideredirect(True)
        self.configure(bg=theme.COL["border"])
        self.resizable(False, False)
        self.result = None
        self._parent = parent
        self._closable = closable
        self._move_off = None
        self._close_hover_img = None
        inner = tk.Frame(self, bg=theme.COL["panel"])
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        self._inner = inner

        self._titlebar = tk.Frame(inner, bg="#1A2040", height=theme.P(38))
        self._titlebar.pack(fill="x")
        self._titlebar.pack_propagate(False)
        self._title_lbl = tk.Label(
            self._titlebar,
            text=title,
            bg="#1A2040",
            fg=theme.COL["text"],
            font=theme.tk_font(12.5, True),
            anchor="w",
        )
        self._title_lbl.pack(side="left", padx=(theme.P(16), 0))
        self._close_photo = None
        self._close_btn = None
        if closable:
            self._close_btn = tk.Label(
                self._titlebar,
                bd=0,
                highlightthickness=0,
                bg="#1A2040",
                cursor="hand2",
            )
            self._close_photo = pil_to_tk(theme.render_win_button("close", "normal"))
            self._close_btn.configure(image=self._close_photo)
            self._close_btn.pack(side="right", padx=(0, theme.P(3)))
            self._close_btn.bind("<Button-1>", lambda e: self.cancel())
            self._close_btn.bind("<Enter>", lambda e: self._close_btn.configure(image=self._close_hover()))
            self._close_btn.bind("<Leave>", lambda e: self._close_btn.configure(image=self._close_photo))
        for w in (self._titlebar, self._title_lbl):
            w.bind("<ButtonPress-1>", self._start_move)
            w.bind("<B1-Motion>", self._do_move)

        self._content = tk.Frame(inner, bg=theme.COL["panel"])
        self._content.pack(fill="both", expand=True, padx=theme.P(22), pady=(theme.P(16), theme.P(18)))
        self._width_px = theme.P(width)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda e: self.cancel())

    def _close_hover(self):
        if self._close_hover_img is None:
            self._close_hover_img = pil_to_tk(theme.render_win_button("close", "hover"))
        return self._close_hover_img

    def _start_move(self, e):
        self._move_off = (e.x_root - self.winfo_x(), e.y_root - self.winfo_y())

    def _do_move(self, e):
        if self._move_off is None:
            return
        x = e.x_root - self._move_off[0]
        y = e.y_root - self._move_off[1]
        self.geometry(f"+{x}+{y}")

    def cancel(self):
        if self._closable:
            self.result = None
            self.close()

    def close(self):
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except tk.TclError:
            pass

    def _center(self, w: int, h: int):
        self.update_idletasks()
        try:
            if self._parent is not None and self._parent.winfo_exists():
                px = self._parent.winfo_rootx()
                py = self._parent.winfo_rooty()
                pw = self._parent.winfo_width()
                ph = self._parent.winfo_height()
            else:
                raise RuntimeError("no parent")
        except Exception:
            px = py = pw = ph = 0
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = px + (pw - w) // 2
        y = py + (ph - h) // 2
        if px == 0 and pw == 0:
            x = (sw - w) // 2
            y = (sh - h) // 2
        x = max(0, min(x, sw - w))
        y = max(0, min(y, sh - h))
        self.geometry(f"{w}x{h}+{x}+{y}")

    def show(self):
        self.update_idletasks()
        w = self._width_px
        h = self.winfo_reqheight()
        self._center(w, h)
        self.deiconify()
        self.lift()
        try:
            self.grab_set()
        except Exception:
            pass
        try:
            self.focus_force()
        except Exception:
            pass
        self.wait_window(self)
        return self.result

    def show_noblock(self):
        self.update_idletasks()
        w = self._width_px
        h = self.winfo_reqheight()
        self._center(w, h)
        self.deiconify()
        self.lift()
        try:
            self.grab_set()
        except Exception:
            pass
        try:
            self.focus_force()
        except Exception:
            pass

    def _run_modal(self):
        return self.show()


def _icon_badge(parent, kind: str) -> tk.Label:
    """标题旁的小色点（信息/警告/错误/成功）。"""
    color = {
        "info": theme.COL["accent_2"],
        "warn": "#FFB454",
        "error": theme.COL["danger"],
        "success": theme.COL["success"],
        "question": theme.COL["accent"],
    }.get(kind, theme.COL["accent_2"])
    d = theme.P(26)
    img = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    m = theme.P(5)
    dr.ellipse((m, m, d - m, d - m), fill=color)
    photo = pil_to_tk(img)
    lbl = tk.Label(parent, image=photo, bg=theme.COL["panel"], bd=0, highlightthickness=0)
    lbl.image = photo  # type: ignore[attr-defined]
    return lbl


def show_message(
    parent,
    title: str,
    message: str,
    *,
    kind: str = "info",
    buttons: Sequence[str] = ("确定",),
    default: int = 0,
    cancel_index: int = 0,
    danger: bool = False,
    wrap_width: Optional[float] = None,
) -> Optional[int]:
    """显示消息框，返回被点击的按钮索引（关闭则为 None）。"""
    dlg = ModalDialog(parent, title, width=440)
    row = tk.Frame(dlg._content, bg=theme.COL["panel"])
    row.pack(fill="both", expand=True)
    if kind != "none":
        badge = _icon_badge(row, kind)
        badge.pack(side="left", anchor="n", padx=(0, theme.P(12)), pady=(theme.P(2), 0))
        wrap = dlg._width_px - theme.P(110)
    else:
        wrap = dlg._width_px - theme.P(44)
    if wrap_width is not None:
        wrap = min(wrap, theme.P(wrap_width))
    lbl = tk.Label(
        row,
        text=message,
        bg=theme.COL["panel"],
        fg=theme.COL["text"],
        font=theme.tk_font(12.5),
        justify="left",
        anchor="w",
        wraplength=wrap,
    )
    lbl.pack(side="left", fill="x", expand=True)

    btn_row = tk.Frame(dlg._content, bg=theme.COL["panel"])
    btn_row.pack(fill="x", pady=(theme.P(20), 0))
    clicked = {"i": None}

    def pick(i: int):
        clicked["i"] = i
        dlg.result = i
        dlg.close()

    for i in reversed(range(len(buttons))):
        is_default = i == default
        style = "primary" if is_default else ("danger" if danger and i == cancel_index else "ghost")
        b = ImageButton(
            btn_row, buttons[i], lambda i=i: pick(i), style=style, height=34, font_size=12.5, min_width=84, padx=20
        )
        b.pack(side="right", padx=((theme.P(10), 0) if i != len(buttons) - 1 else 0))
    dlg.bind("<Return>", lambda e: pick(default))
    res = dlg.show()
    return clicked["i"] if res is None else res


def ask_confirm(
    parent,
    title: str,
    message: str,
    *,
    ok_text: str = "确定",
    cancel_text: str = "取消",
    danger: bool = False,
) -> bool:
    idx = show_message(
        parent, title, message, kind="question", buttons=(ok_text, cancel_text), default=0, cancel_index=1, danger=danger
    )
    return idx in (0, None) if idx is None else idx == 0


def ask_password(parent, file_name: str, *, first: bool = True) -> Optional[str]:
    """询问 PDF 密码，取消返回 None。"""
    dlg = ModalDialog(parent, "需要密码", width=440)
    msg = "此 PDF 已加密，请输入打开密码：" if first else "密码不正确，请重新输入："
    lbl = tk.Label(
        dlg._content,
        text=msg + "\n" + file_name,
        bg=theme.COL["panel"],
        fg=theme.COL["text"],
        font=theme.tk_font(12.5),
        justify="left",
        anchor="w",
        wraplength=dlg._width_px - theme.P(16),
    )
    lbl.pack(fill="x")
    entry_frame = tk.Frame(dlg._content, bg="#2C3559")
    entry_frame.pack(fill="x", pady=(theme.P(14), 0))
    entry = tk.Entry(
        entry_frame,
        bg="#0E1328",
        fg=theme.COL["text"],
        insertbackground=theme.COL["text"],
        relief="flat",
        bd=0,
        highlightthickness=0,
        font=theme.tk_font(13),
        show="●",
    )
    entry.pack(fill="x", padx=1, pady=1, ipady=theme.P(7))

    btn_row = tk.Frame(dlg._content, bg=theme.COL["panel"])
    btn_row.pack(fill="x", pady=(theme.P(18), 0))

    def submit(_e=None):
        dlg.result = entry.get()
        dlg.close()

    def cancel(_e=None):
        dlg.result = None
        dlg.close()

    ok = ImageButton(btn_row, "确定", submit, style="primary", height=34, font_size=12.5, min_width=84, padx=20)
    ok.pack(side="right")
    cancel_btn = ImageButton(
        btn_row, "取消", cancel, style="ghost", height=34, font_size=12.5, min_width=84, padx=20
    )
    cancel_btn.pack(side="right", padx=(0, theme.P(10)))
    entry.bind("<Return>", submit)
    dlg.bind("<Escape>", cancel)
    dlg.bind("<Return>", submit)
    dlg.after(30, lambda: (entry.focus_set(), entry.selection_range(0, "end")))
    res = dlg.show()
    return res if res else None


class ProgressDialog(ModalDialog):
    """合并进度对话框（不阻塞，通过 set_progress 更新）。"""

    def __init__(self, parent, title: str, message: str, on_cancel: Callable[[], None]):
        super().__init__(parent, title, width=460)
        self._on_cancel = on_cancel
        self._closed = False
        self._cancelling = False
        lbl = tk.Label(
            self._content,
            text=message,
            bg=theme.COL["panel"],
            fg=theme.COL["text"],
            font=theme.tk_font(12.5),
            anchor="w",
            justify="left",
            wraplength=self._width_px - theme.P(12),
        )
        lbl.pack(fill="x")
        self._pct_lbl = tk.Label(
            self._content, text="0%", bg=theme.COL["panel"], fg=theme.COL["muted"], font=theme.tk_font(11.5), anchor="w"
        )
        self._pct_lbl.pack(fill="x", pady=(theme.P(6), 0))
        self._bar_w = self._width_px - theme.P(44)
        self._bar_h = theme.P(10)
        self._bar = tk.Canvas(
            self._content,
            width=self._bar_w,
            height=self._bar_h,
            bg=theme.COL["panel"],
            highlightthickness=0,
            bd=0,
        )
        self._bar.pack(fill="x", pady=(theme.P(6), 0))
        self._fill_photo = None
        self._track_photo = pil_to_tk(theme.panel_image(self._bar_w, self._bar_h, "#1C2340", radius=5))
        self._bar.create_image(0, 0, image=self._track_photo, anchor="nw", tags="track")
        self._fill_photo = None
        self._fill_item = None
        btn_row = tk.Frame(self._content, bg=theme.COL["panel"])
        btn_row.pack(fill="x", pady=(theme.P(18), 0))
        self._cancel_btn = ImageButton(
            btn_row, "取消", self._cancel, style="ghost", height=34, font_size=12.5, min_width=84, padx=20
        )
        self._cancel_btn.pack(side="right")
        self._message_lbl = lbl

    def _cancel(self):
        if self._closed or self._cancelling:
            return
        self._cancelling = True
        self._cancel_btn.set_enabled(False)
        self._cancel_btn.set_text("正在取消…", min_width=84)
        try:
            self._on_cancel()
        except Exception:
            pass

    def cancel(self):
        self._cancel()

    def set_progress(self, done: int, total: int):
        if self._closed:
            return
        total = max(1, total)
        frac = max(0.0, min(1.0, done / total))
        try:
            w = max(1, int(self._bar_w * frac))
            img = theme.panel_image(w, self._bar_h, "#7C5CFF", radius=5)
            # 渐变填充
            from theme import linear_gradient

            grad = linear_gradient(w, self._bar_h, "#6A5CFA", "#B06CFF", "h").convert("RGBA")
            grad.putalpha(theme.rounded_mask(w, self._bar_h, theme.P(5), ss=2))
            self._fill_photo = pil_to_tk(grad)
            if self._fill_item is None:
                self._fill_item = self._bar.create_image(0, 0, image=self._fill_photo, anchor="nw", tags="fill")
            else:
                self._bar.itemconfigure(self._fill_item, image=self._fill_photo)
            self._pct_lbl.configure(text=f"{int(round(frac * 100))}%  ({done}/{total} 页)")
        except tk.TclError:
            pass

    def set_message(self, text: str):
        if not self._closed:
            try:
                self._message_lbl.configure(text=text)
            except tk.TclError:
                pass

    def finish(self):
        if self._closed:
            return
        self._closed = True
        self.close()
