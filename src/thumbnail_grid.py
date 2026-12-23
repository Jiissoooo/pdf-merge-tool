"""缩略图网格：虚拟化渲染、滚动、选择（Ctrl/Shift/框选）、拖拽排序、外部文件拖入。"""
from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass
from typing import Callable, Optional

from PIL import Image, ImageChops, ImageDraw, ImageTk

import theme


@dataclass
class PageItem:
    uid: int
    source_uid: int
    file_name: str
    source_path: str
    page_index: int  # 在该 PDF 内的 0-based 页码
    thumb: Optional[Image.Image] = None  # PIL RGBA
    error: Optional[str] = None

    @property
    def page_no(self) -> int:
        return self.page_index + 1


class ThumbnailGrid(tk.Frame):
    GAP_X = 14
    GAP_Y = 14
    PAD = 20
    EDGE_ZONE = 60  # 拖拽到上下边缘自动滚动

    def __init__(
        self,
        master,
        *,
        on_selection_change: Optional[Callable[[], None]] = None,
        on_order_change: Optional[Callable[[], None]] = None,
        on_open_file: Optional[Callable[[str], None]] = None,
        on_drop_files: Optional[Callable[[list[str]], None]] = None,
        on_delete_key: Optional[Callable[[], None]] = None,
        on_select_all: Optional[Callable[[], None]] = None,
        on_visible_change: Optional[Callable[[list[int]], None]] = None,
    ):
        super().__init__(master, bg=theme.COL["bg"], bd=0, highlightthickness=0)
        self.items: list[PageItem] = []
        self.selected: set[int] = set()
        self._anchor: Optional[int] = None
        self._cursor = 0
        self._hover_index: Optional[int] = None
        self._dimmed_uids: set[int] = set()
        self._visible_indices: list[int] = []

        self._on_selection_change = on_selection_change or (lambda: None)
        self._on_order_change = on_order_change or (lambda: None)
        self._on_open_file = on_open_file or (lambda p: None)
        self._on_drop_files = on_drop_files or (lambda p: None)
        self._on_delete_key = on_delete_key or (lambda: None)
        self._on_select_all = on_select_all or (lambda: None)
        self._on_visible_change = on_visible_change or (lambda idx: None)

        self._cw, self._ch = theme.card_size()
        self._empty_photo: Optional[ImageTk.PhotoImage] = None
        self._placeholder_photo: Optional[ImageTk.PhotoImage] = None
        self._visible: dict[int, dict] = {}
        self._photos: dict[tuple, ImageTk.PhotoImage] = {}
        self._dnd_photo: Optional[ImageTk.PhotoImage] = None
        self._dnd_overlay: Optional[tk.Label] = None
        self._dnd_count_lbl: Optional[tk.Label] = None

        self._drag: Optional[dict] = None
        self._press: Optional[dict] = None
        self._autoscroll_job: Optional[str] = None
        self._auto_dir = 0
        self._marquee: Optional[dict] = None
        self._columns = 1
        self._total_h = 0
        self._relayout_job: Optional[str] = None

        self._build_widgets()
        self._bind_events()

    # ------------------------------------------------------------ 构建
    def _build_widgets(self):
        from widgets import SlimScrollbar

        self._vbar = tk.Frame(self, bg=theme.COL["bg"], width=theme.P(14))
        self._vbar.pack(side="right", fill="y")
        self._vbar.pack_propagate(False)
        self._scrollbar = SlimScrollbar(self._vbar, self._on_scrollbar, width=10)
        self._scrollbar.pack(fill="y", expand=True)

        self.canvas = tk.Canvas(
            self,
            bg=theme.COL["bg"],
            bd=0,
            highlightthickness=0,
            yscrollincrement=theme.P(24),
            takefocus=1,
        )
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.configure(yscrollcommand=self._scrollbar.set)

    def _bind_events(self):
        c = self.canvas
        c.bind("<Configure>", self._on_canvas_configure)
        c.bind("<MouseWheel>", self._on_mousewheel)
        c.bind("<ButtonPress-1>", self._on_button_press)
        c.bind("<B1-Motion>", self._on_motion)
        c.bind("<ButtonRelease-1>", self._on_release)
        c.bind("<Double-Button-1>", self._on_double_click)
        c.bind("<Motion>", self._on_motion_hover)
        c.bind("<Leave>", self._on_canvas_leave)
        c.bind("<ButtonPress-3>", self._on_right_click)
        c.bind("<Control-a>", lambda e: (self._on_select_all(), "break")[1])
        c.bind("<Delete>", lambda e: (self._on_delete_key(), "break")[1])
        c.bind("<BackSpace>", lambda e: (self._on_delete_key(), "break")[1])
        c.bind("<Home>", lambda e: self._key_scroll(0))
        c.bind("<End>", lambda e: self._key_scroll(1))
        c.bind("<Prior>", lambda e: self._page_scroll(-1))
        c.bind("<Next>", lambda e: self._page_scroll(1))
        c.bind("<Up>", lambda e: self._move_cursor(-self._columns, shift=False))
        c.bind("<Down>", lambda e: self._move_cursor(self._columns, shift=False))
        c.bind("<Left>", lambda e: self._move_cursor(-1, shift=False))
        c.bind("<Right>", lambda e: self._move_cursor(1, shift=False))
        c.bind("<Shift-Up>", lambda e: self._move_cursor(-self._columns, shift=True))
        c.bind("<Shift-Down>", lambda e: self._move_cursor(self._columns, shift=True))
        c.bind("<Shift-Left>", lambda e: self._move_cursor(-1, shift=True))
        c.bind("<Shift-Right>", lambda e: self._move_cursor(1, shift=True))
        c.bind("<Control-Home>", lambda e: self._move_cursor(-10**9, shift=False))
        c.bind("<Control-End>", lambda e: self._move_cursor(10**9, shift=False))
        self.bind("<MouseWheel>", self._on_mousewheel)
        self._register_file_drop()

    def _register_file_drop(self):
        """注册外部文件拖入（tkdnd）。"""
        for w in (self.canvas, self):
            register = getattr(w, "drop_target_register", None)
            dnd_bind = getattr(w, "dnd_bind", None)
            if register is None or dnd_bind is None:
                continue
            try:
                register("DND_Files")
                dnd_bind("<<DropEnter>>", self._file_drop_enter)
                dnd_bind("<<DropLeave>>", self._file_drop_leave)
                dnd_bind("<<Drop>>", self._file_drop)
            except Exception:
                pass

    def _file_drop_enter(self, _event=None):
        if self._drag is None:
            try:
                self.canvas.configure(bg="#111a3d")
            except tk.TclError:
                pass
        return "copy"

    def _file_drop_leave(self, _event=None):
        try:
            self.canvas.configure(bg=theme.COL["bg"])
        except tk.TclError:
            pass
        return "copy"

    def _file_drop(self, event):
        self._file_drop_leave()
        try:
            data = getattr(event, "data", "") or ""
            parts = self.tk.splitlist(data)
        except Exception:
            parts = []
        files = []
        for p in parts:
            p = str(p).strip()
            if p:
                files.append(p)
        if files:
            self.after_idle(lambda: self._on_drop_files(files))
        return "copy"

    # ------------------------------------------------------------ 滚动条回调
    def _on_scrollbar(self, *args):
        try:
            self.canvas.yview(*args)
        except tk.TclError:
            return
        self._schedule_render()

    # ------------------------------------------------------------ 数据与布局
    def _max_columns(self, view_w: int) -> int:
        pad = theme.P(self.PAD)
        gx = theme.P(self.GAP_X)
        avail = max(1, view_w - pad * 2)
        return max(1, (avail + gx) // (self._cw + gx))

    def _layout_for(self, count: int, view_w: Optional[int] = None) -> dict:
        if view_w is None:
            view_w = max(1, self.canvas.winfo_width())
        pad = theme.P(self.PAD)
        gx = theme.P(self.GAP_X)
        gy = theme.P(self.GAP_Y)
        cw, ch = self._cw, self._ch
        max_cols = self._max_columns(view_w)
        n = max(0, count)
        cols = max(1, min(max_cols, n)) if n else max_cols
        rows = (n + cols - 1) // cols if n else 0
        total_w = cols * cw + (cols - 1) * gx
        avail = max(1, view_w - pad * 2)
        left = pad + max(0, (avail - total_w) // 2)
        total_h = pad * 2 + rows * ch + max(0, rows - 1) * gy if rows else 0
        return {
            "pad": pad,
            "gx": gx,
            "gy": gy,
            "cw": cw,
            "ch": ch,
            "cols": cols,
            "rows": rows,
            "left": left,
            "total_h": total_h,
            "view_w": view_w,
        }

    def _bbox_in(self, index: int, layout: dict) -> tuple[int, int, int, int]:
        col = index % layout["cols"]
        row = index // layout["cols"]
        x = layout["left"] + col * (layout["cw"] + layout["gx"])
        y = layout["pad"] + row * (layout["ch"] + layout["gy"])
        return x, y, x + layout["cw"], y + layout["ch"]

    def item_index_at(self, cx: float, cy: float, layout: Optional[dict] = None) -> Optional[int]:
        n = len(self.items)
        if n == 0:
            return None
        lay = layout or self._layout_for(n)
        col = int((cx - lay["left"]) // (lay["cw"] + lay["gx"]))
        if col < 0 or col >= lay["cols"]:
            return None
        x0 = lay["left"] + col * (lay["cw"] + lay["gx"])
        if not (x0 <= cx <= x0 + lay["cw"]):
            return None
        row = int((cy - lay["pad"]) // (lay["ch"] + lay["gy"]))
        if row < 0:
            return None
        y0 = lay["pad"] + row * (lay["ch"] + lay["gy"])
        if not (y0 <= cy <= y0 + lay["ch"]):
            return None
        idx = row * lay["cols"] + col
        if 0 <= idx < n:
            return idx
        return None

    # ------------------------------------------------------------ 滚动
    def _can_scroll(self) -> bool:
        return self._total_h > self.canvas.winfo_height() + 1

    def _scroll_to(self, y: float):
        view_h = self.canvas.winfo_height()
        if self._total_h <= view_h:
            return
        max_top = self._total_h - view_h
        y = max(0.0, min(float(max_top), float(y)))
        self.canvas.yview_moveto(y / max(1, self._total_h))

    def _page_scroll(self, direction: int):
        view_h = self.canvas.winfo_height()
        self._scroll_to(self.canvas.canvasy(0) + direction * view_h * 0.85)
        self._schedule_render()
        return "break"

    def _key_scroll(self, where: int):
        self._scroll_to(0 if where == 0 else self._total_h)
        self._schedule_render()
        return "break"

    def _on_mousewheel(self, event):
        if not self.items:
            return "break"
        delta = event.delta
        if delta == 0:
            return "break"
        steps = -delta / 120.0
        amount = int(steps * theme.P(86))
        top = self.canvas.canvasy(0)
        self._scroll_to(top + amount)
        self._schedule_render()
        return "break"

    def _schedule_render(self):
        """滚动后合并渲染请求。"""
        if self._render_job_pending:
            return
        self._render_job_pending = True
        self.after_idle(self._flush_render)

    _render_job_pending = False

    def _flush_render(self):
        self._render_job_pending = False
        self._render_visible()

    # ------------------------------------------------------------ 生命周期
    def _on_canvas_configure(self, _e=None):
        self._relayout()
        self._render_visible(force=True)

    def _relayout(self):
        view_w = max(1, self.canvas.winfo_width())
        layout = self._layout_for(len(self.items), view_w)
        self._columns = layout["cols"]
        self._total_h = layout["total_h"]
        # 保持顶部位置相对不变
        top = self.canvas.canvasy(0)
        self.canvas.configure(scrollregion=(0, 0, view_w, max(1, layout["total_h"])))
        if self._total_h > self.canvas.winfo_height():
            max_top = self._total_h - self.canvas.winfo_height()
            top = max(0.0, min(float(max_top), top))
            self.canvas.yview_moveto(top / max(1, self._total_h))
        else:
            self.canvas.yview_moveto(0)
        self._layout = layout
        self._render_empty(layout)
        return layout

    def _render_empty(self, layout: dict):
        self.canvas.delete("empty")
        self._empty_photo = None
        if self.items:
            return
        vw = max(1, self.canvas.winfo_width())
        vh = max(1, self.canvas.winfo_height())
        pw = min(theme.P(600), max(theme.P(280), vw - theme.P(80)))
        ph = min(theme.P(280), max(theme.P(190), vh - theme.P(80)))
        img = theme.empty_canvas_image(pw, ph)
        self._empty_photo = ImageTk.PhotoImage(img)
        self.canvas.create_image(vw // 2, vh // 2, image=self._empty_photo, anchor="center", tags="empty")

    # ------------------------------------------------------------ 卡片图像
    def _card_key(self, index: int, item: PageItem, selected: bool, hovered: bool, dimmed: bool):
        return (index, item.uid, id(item.thumb), selected, hovered, dimmed)

    def _build_card_image(self, item: PageItem, index: int, selected: bool, hovered: bool, dimmed: bool) -> Image.Image:
        base = theme.card_base_image("selected" if selected else ("hover" if hovered else "normal")).copy()
        tx, ty, tw, th = theme.card_thumb_slot()
        thumb = item.thumb
        if thumb is not None:
            im = thumb
            if im.width > tw or im.height > th:
                im = im.copy()
                im.thumbnail((tw, th), Image.LANCZOS)
            ix = tx + (tw - im.width) // 2
            iy = ty + (th - im.height) // 2
            mask = theme.rounded_mask(im.width, im.height, theme.P(8), ss=4)
            im = im.copy()
            im.putalpha(ImageChops.multiply(im.getchannel("A"), mask))
            base.alpha_composite(im, dest=(ix, iy))
        else:
            base.alpha_composite(theme.placeholder_image(), dest=(tx, ty))
            d = ImageDraw.Draw(base)
            msg = "无法预览" if item.error else "加载中…"
            d.text(
                (tx + tw // 2, ty + int(th * 0.69)),
                msg,
                font=theme.font(theme.P(10.5)),
                fill=theme.rgba("#D2778A" if item.error else "#8A94B8"),
                anchor="mm",
            )
        bx, by = theme.card_badge_pos()
        base.alpha_composite(theme.badge_image(str(index + 1)), dest=(bx, by))
        if selected:
            cx, cy = theme.card_check_pos()
            base.alpha_composite(theme.check_image(theme.P(20)), dest=(cx, cy))
        d = ImageDraw.Draw(base)
        tx_, y_name, y_page, tw_ = theme.card_text_pos()
        f_name = theme.font(theme.P(11.5))
        name = theme.truncate_text(item.file_name, f_name, tw_ - theme.P(2))
        d.text((tx_, y_name), name, font=f_name, fill=theme.rgba("#F0F2FF" if selected else "#C0C8E6"), anchor="la")
        d.text((tx_, y_page), f"第 {item.page_no} 页", font=theme.font(theme.P(10.5)), fill=theme.rgba("#8A94B8"), anchor="la")
        if dimmed:
            alpha = base.getchannel("A").point(lambda v: int(v * 0.28))
            base.putalpha(alpha)
        return base

    def _get_photo(self, index: int, selected: bool, hovered: bool, dimmed: bool) -> ImageTk.PhotoImage:
        item = self.items[index]
        key = self._card_key(index, item, selected, hovered, dimmed)
        photo = self._photos.get(key)
        if photo is None:
            img = self._build_card_image(item, index, selected, hovered, dimmed)
            photo = ImageTk.PhotoImage(img)
            if len(self._photos) > 160:
                for k in list(self._photos.keys())[:60]:
                    self._photos.pop(k, None)
            self._photos[key] = photo
        return photo

    def _render_visible(self, force: bool = False):
        canvas = self.canvas
        n = len(self.items)
        layout = self._layout_for(n)
        self._layout = layout
        self._columns = layout["cols"]
        self._total_h = layout["total_h"]
        if n == 0:
            if self._visible:
                self._visible.clear()
            canvas.delete("card")
            self._render_empty(layout)
            self._notify_visible([])
            return
        top = canvas.canvasy(0)
        view_h = max(1, canvas.winfo_height())
        row_h = layout["ch"] + layout["gy"]
        first_row = max(0, int((top - layout["pad"]) // row_h) - 1)
        last_row = int((top + view_h - layout["pad"]) // row_h) + 1
        cols = layout["cols"]
        first_idx = first_row * cols
        last_idx = min(n - 1, (last_row + 1) * cols - 1)
        wanted = list(range(first_idx, last_idx + 1))
        wanted_set = set(wanted)
        for idx in list(self._visible.keys()):
            if idx not in wanted_set:
                canvas.delete(self._visible[idx]["tag"])
                self._visible.pop(idx, None)
        for idx in wanted:
            item = self.items[idx]
            selected = item.uid in self.selected
            hovered = self._hover_index == idx
            dimmed = item.uid in self._dimmed_uids
            info = self._visible.get(idx)
            if (
                info is not None
                and not force
                and info["uid"] == item.uid
                and info["thumb"] is item.thumb
                and info["selected"] == selected
                and info["hovered"] == hovered
                and info["dimmed"] == dimmed
            ):
                continue
            if info is not None:
                canvas.delete(info["tag"])
                self._visible.pop(idx, None)
            x0, y0, _x1, _y1 = self._bbox_in(idx, layout)
            photo = self._get_photo(idx, selected, hovered, dimmed)
            tag = f"card_{item.uid}_{idx}"
            img_item = canvas.create_image(x0, y0, image=photo, anchor="nw", tags=("card", tag))
            self._visible[idx] = {
                "uid": item.uid,
                "idx": idx,
                "tag": tag,
                "item": img_item,
                "photo": photo,
                "thumb": item.thumb,
                "selected": selected,
                "hovered": hovered,
                "dimmed": dimmed,
            }
        self._visible_indices = wanted
        self._notify_visible(wanted)

    def _notify_visible(self, indices: list[int]):
        try:
            self._on_visible_change(list(indices))
        except Exception:
            pass

    def _render_single(self, index: int):
        info = self._visible.get(index)
        if info is None:
            return
        if index >= len(self.items):
            return
        item = self.items[index]
        if info["uid"] != item.uid:
            self._render_visible(force=True)
            return
        selected = item.uid in self.selected
        hovered = self._hover_index == index
        dimmed = item.uid in self._dimmed_uids
        photo = self._get_photo(index, selected, hovered, dimmed)
        self.canvas.itemconfigure(info["item"], image=photo)
        info.update({"selected": selected, "hovered": hovered, "dimmed": dimmed, "photo": photo, "thumb": item.thumb})

    # ------------------------------------------------------------ 外部调用
    def full_refresh(self, keep_scroll: bool = True):
        """items 变化后调用：重新布局与渲染。"""
        self.update_idletasks()
        top = self.canvas.canvasy(0) if keep_scroll else 0
        self._photos.clear()
        self.canvas.delete("card")
        self._visible.clear()
        self._render_empty(self._layout_for(len(self.items)))
        layout = self._layout_for(len(self.items))
        self._columns = layout["cols"]
        self._total_h = layout["total_h"]
        self.canvas.configure(scrollregion=(0, 0, layout["view_w"], max(1, layout["total_h"])))
        view_h = self.canvas.winfo_height()
        if self._total_h > view_h:
            max_top = self._total_h - view_h
            top = max(0.0, min(float(max_top), top))
            self.canvas.yview_moveto(top / max(1, self._total_h))
        else:
            self.canvas.yview_moveto(0)
        self._render_visible(force=True)

    def refresh_cards(self):
        """选择/悬停变化后刷新已渲染卡片。"""
        for idx in list(self._visible.keys()):
            self._render_single(idx)

    def rebuild_orders(self):
        """顺序变化后重绘所有可见卡片。"""
        self._photos.clear()
        self.canvas.delete("card")
        self._visible.clear()
        self.update_idletasks()
        layout = self._layout_for(len(self.items))
        self.canvas.configure(scrollregion=(0, 0, layout["view_w"], max(1, layout["total_h"])))
        self._render_visible(force=True)

    def refresh_item(self, uid: int):
        """某个 item 的缩略图更新后刷新其卡片。"""
        for idx, info in list(self._visible.items()):
            if info["uid"] == uid:
                self._render_single(idx)
                return

    def scroll_to_item(self, index: int):
        if not (0 <= index < len(self.items)):
            return
        layout = self._layout_for(len(self.items))
        _x0, y0, _x1, y1 = self._bbox_in(index, layout)
        view_h = self.canvas.winfo_height()
        self._scroll_to(y0 - theme.P(12))
        self._schedule_render()

    def ensure_visible(self, index: int):
        if not (0 <= index < len(self.items)):
            return
        layout = self._layout_for(len(self.items))
        _x0, y0, _x1, y1 = self._bbox_in(index, layout)
        top = self.canvas.canvasy(0)
        view_h = self.canvas.winfo_height()
        if y0 < top:
            self._scroll_to(y0 - theme.P(10))
        elif y1 > top + view_h:
            self._scroll_to(y1 - view_h + theme.P(10))
        self._schedule_render()

    # ------------------------------------------------------------ 选择
    def selected_indices(self) -> list[int]:
        return [i for i, it in enumerate(self.items) if it.uid in self.selected]

    def select_only(self, index: int):
        if not (0 <= index < len(self.items)):
            return
        self.selected = {self.items[index].uid}
        self._anchor = index
        self._cursor = index
        self.refresh_cards()
        self._on_selection_change()

    def select_range(self, a: int, b: int, base: Optional[set[int]] = None):
        lo, hi = sorted((a, b))
        lo, hi = max(0, lo), min(len(self.items) - 1, hi)
        self.selected = set(base) if base else set()
        self.selected.update(self.items[i].uid for i in range(lo, hi + 1))
        self.refresh_cards()
        self._on_selection_change()

    def toggle_index(self, index: int):
        if not (0 <= index < len(self.items)):
            return
        uid = self.items[index].uid
        if uid in self.selected:
            self.selected.discard(uid)
        else:
            self.selected.add(uid)
        self._anchor = index
        self._cursor = index
        self.refresh_cards()
        self._on_selection_change()

    def clear_selection(self):
        if self.selected:
            self.selected.clear()
            self._anchor = None
            self.refresh_cards()
            self._on_selection_change()

    def select_all(self):
        self.selected = {it.uid for it in self.items}
        self.refresh_cards()
        self._on_selection_change()

    def _move_cursor(self, delta: int, shift: bool) -> str:
        n = len(self.items)
        if n == 0:
            return "break"
        if not (0 <= self._cursor < n):
            self._cursor = 0
        new = max(0, min(n - 1, self._cursor + delta))
        if shift and self._anchor is not None:
            self._cursor = new
            self.selected = {self.items[i].uid for i in range(min(self._anchor, new), max(self._anchor, new) + 1)}
            self.refresh_cards()
            self._on_selection_change()
            self.ensure_visible(new)
            return "break"
        self._cursor = new
        self._anchor = new
        self.selected = {self.items[new].uid}
        self.refresh_cards()
        self._on_selection_change()
        self.ensure_visible(new)
        return "break"

    # ------------------------------------------------------------ 鼠标
    def _event_xy(self, event):
        return self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)

    def _inside_canvas(self, x_root: int, y_root: int) -> bool:
        x0 = self.canvas.winfo_rootx()
        y0 = self.canvas.winfo_rooty()
        return x0 <= x_root <= x0 + self.canvas.winfo_width() and y0 <= y_root <= y0 + self.canvas.winfo_height()

    def _on_button_press(self, event):
        try:
            self.canvas.focus_set()
        except tk.TclError:
            pass
        if self._drag is not None:
            return
        cx, cy = self._event_xy(event)
        idx = self.item_index_at(cx, cy)
        ctrl = bool(event.state & 0x0004)
        shift = bool(event.state & 0x0001)
        if idx is None:
            if not ctrl and not shift:
                self.clear_selection()
            self._marquee = {"x0": cx, "y0": cy, "base": set(self.selected) if ctrl else set()}
            return
        if ctrl:
            self.toggle_index(idx)
            self._press = None
            return
        if shift and self._anchor is not None:
            self.select_range(self._anchor, idx)
            self._cursor = idx
            self._press = None
            return
        uid = self.items[idx].uid
        keep_multi = uid in self.selected and len(self.selected) > 1
        if not keep_multi:
            self.select_only(idx)
        else:
            self._anchor = idx
            self._cursor = idx
        self._press = {"x": event.x, "y": event.y, "index": idx, "keep_multi": keep_multi}

    def _on_motion_hover(self, event):
        if self._drag is not None or self._marquee is not None:
            return
        cx, cy = self._event_xy(event)
        idx = self.item_index_at(cx, cy)
        if idx != self._hover_index:
            prev = self._hover_index
            self._hover_index = idx
            if prev is not None:
                self._render_single(prev)
            if idx is not None:
                self._render_single(idx)
                self.canvas.configure(cursor="hand2")
            else:
                self.canvas.configure(cursor="")

    def _on_canvas_leave(self, _e=None):
        if self._drag is None and self._marquee is None:
            prev = self._hover_index
            self._hover_index = None
            if prev is not None:
                self._render_single(prev)
            try:
                self.canvas.configure(cursor="")
            except tk.TclError:
                pass

    def _on_motion(self, event):
        if self._marquee is not None:
            self._update_marquee(event)
            return
        if self._drag is not None:
            self._update_drag(event)
            return
        press = self._press
        if press is not None:
            dx = abs(event.x - press["x"])
            dy = abs(event.y - press["y"])
            if dx > theme.P(5) or dy > theme.P(5):
                self._start_drag(event, press["index"])
                self._press = None

    def _on_release(self, event):
        if self._marquee is not None:
            self._finish_marquee(event)
            return
        press = self._press
        self._press = None
        if self._drag is not None:
            drag = self._drag
            if self._inside_canvas(event.x_root, event.y_root):
                cx, cy = self._event_xy(event)
                insert_at = self._drop_insert_index(cx, cy, drag)
                self._finish_drag(drag, insert_at)
            else:
                self._finish_drag(drag, None)
            return
        if press is not None and press.get("keep_multi") and not self._marquee:
            idx = press["index"]
            if 0 <= idx < len(self.items):
                self.select_only(idx)

    def _on_double_click(self, event):
        cx, cy = self._event_xy(event)
        idx = self.item_index_at(cx, cy)
        if idx is not None:
            self._on_open_file(self.items[idx].source_path)

    def _on_right_click(self, event):
        cx, cy = self._event_xy(event)
        idx = self.item_index_at(cx, cy)
        if idx is None:
            return
        uid = self.items[idx].uid
        if uid not in self.selected:
            self.select_only(idx)

    # ------------------------------------------------------------ 框选
    def _update_marquee(self, event):
        m = self._marquee
        if m is None:
            return
        cx, cy = self._event_xy(event)
        self.canvas.delete("marquee")
        x0, y0 = m["x0"], m["y0"]
        self.canvas.create_rectangle(
            min(x0, cx), min(y0, cy), max(x0, cx), max(y0, cy),
            outline="#9A7DFF", width=max(1, theme.P(1)), dash=(theme.P(4), theme.P(3)), tags="marquee",
        )

    def _finish_marquee(self, event):
        m = self._marquee
        self._marquee = None
        if m is None:
            return
        self.canvas.delete("marquee")
        cx, cy = self._event_xy(event)
        x0, y0, x1, y1 = min(m["x0"], cx), min(m["y0"], cy), max(m["x0"], cx), max(m["y0"], cy)
        if abs(x1 - x0) < theme.P(3) and abs(y1 - y0) < theme.P(3):
            return
        layout = self._layout_for(len(self.items))
        new_sel = set(m.get("base") or set())
        for i in range(len(self.items)):
            bx0, by0, bx1, by1 = self._bbox_in(i, layout)
            if bx1 >= x0 and bx0 <= x1 and by1 >= y0 and by0 <= y1:
                new_sel.add(self.items[i].uid)
        self.selected = new_sel
        self.refresh_cards()
        self._on_selection_change()

    # ------------------------------------------------------------ 拖拽排序
    def _start_drag(self, event, index: int):
        if not (0 <= index < len(self.items)):
            return
        uid = self.items[index].uid
        if uid in self.selected and len(self.selected) > 1:
            indices = sorted(self.selected_indices())
        else:
            self.select_only(index)
            indices = [index]
        drag = {
            "indices": indices,
            "uids": {self.items[i].uid for i in indices},
            "last_target": None,
            "ghost_offset": None,
        }
        self._drag = drag
        self._dimmed_uids = set(drag["uids"])
        self._hover_index = None
        self._photos.clear()
        for idx in list(self._visible.keys()):
            self._render_single(idx)
        self._make_drag_ghost(index, len(indices))
        self._update_drag(event)
        self.canvas.configure(cursor="fleur")

    def _make_drag_ghost(self, index: int, count: int):
        item = self.items[index]
        img = self._build_card_image(item, index, True, True, False)
        scale = 0.9
        w, h = max(1, int(img.width * scale)), max(1, int(img.height * scale))
        img = img.resize((w, h), Image.LANCZOS)
        self._dnd_photo = ImageTk.PhotoImage(img)
        if self._dnd_overlay is None:
            self._dnd_overlay = tk.Label(self.canvas, bd=0, highlightthickness=0, bg=theme.COL["bg"])
        self._dnd_overlay.configure(image=self._dnd_photo)
        self._dnd_overlay.place(x=0, y=0)
        self._dnd_overlay.lift()
        if count > 1:
            if self._dnd_count_lbl is None:
                self._dnd_count_lbl = tk.Label(self.canvas, bd=0, bg=theme.COL["bg"])
            badge = theme.badge_image(f"{count} 页")
            self._count_photo = ImageTk.PhotoImage(badge)
            self._dnd_count_lbl.configure(image=self._count_photo)
            self._dnd_count_lbl.place(x=0, y=0)
            self._dnd_count_lbl.lift()
        else:
            if self._dnd_count_lbl is not None:
                self._dnd_count_lbl.place_forget()

    def _update_drag(self, event):
        drag = self._drag
        if drag is None:
            return
        # 浮层位置
        if self._dnd_overlay is not None:
            w = self._dnd_overlay.winfo_reqwidth()
            h = self._dnd_overlay.winfo_reqheight()
            ox, oy = event.x - w // 2, event.y - h // 2
            self._dnd_overlay.place(x=ox, y=oy)
            if self._dnd_count_lbl is not None and len(drag["indices"]) > 1:
                self._dnd_count_lbl.place(x=ox + w - theme.P(10), y=oy + h - theme.P(22))
        cx, cy = self._event_xy(event)
        insert_at = self._drop_insert_index(cx, cy, drag)
        if insert_at != drag["last_target"]:
            drag["last_target"] = insert_at
            self._draw_drop_indicator(insert_at, drag)
        self._maybe_autoscroll(event)

    def _remaining(self, drag: dict) -> list[PageItem]:
        uids = drag["uids"]
        return [it for it in self.items if it.uid not in uids]

    def _drop_insert_index(self, cx: float, cy: float, drag: dict) -> int:
        """根据指针位置计算插入到剩余项列表中的下标（0..len(remaining)）。"""
        remaining = self._remaining(drag)
        m = len(remaining)
        if m == 0:
            return 0
        layout = self._layout_for(m)
        cols = layout["cols"]
        row_h = layout["ch"] + layout["gy"]
        cur_row = int((cy - layout["pad"]) // row_h)
        if cy < layout["pad"]:
            return 0
        count = 0
        for i in range(m):
            col = i % cols
            row = i // cols
            x0, y0, x1, y1 = self._bbox_in(i, layout)
            center_x = (x0 + x1) / 2
            if row < cur_row or (row == cur_row and center_x < cx):
                count += 1
            else:
                break
        return max(0, min(m, count))

    def _draw_drop_indicator(self, insert_at: int, drag: dict):
        self.canvas.delete("drop_ind")
        remaining = self._remaining(drag)
        m = len(remaining)
        if m == 0:
            return
        layout = self._layout_for(m)
        gx = layout["gx"]
        gy = layout["gy"]
        if insert_at < m:
            x0, y0, x1, y1 = self._bbox_in(insert_at, layout)
            x = x0 - gx // 2
            top, bottom = y0, y1
        else:
            x0, y0, x1, y1 = self._bbox_in(m - 1, layout)
            x = x1 + gx // 2
            top, bottom = y0, y1
        bar_w = max(3, theme.P(4))
        self.canvas.create_line(
            x, top + theme.P(6), x, bottom - theme.P(6), fill="#9A7DFF", width=bar_w, capstyle="round", tags="drop_ind"
        )
        r = theme.P(4)
        for yy in (top + theme.P(6), bottom - theme.P(6)):
            self.canvas.create_oval(x - r, yy - r, x + r, yy + r, fill="#C9B6FF", outline="", tags="drop_ind")

    def _clear_drag_visuals(self):
        self.canvas.delete("drop_ind")
        if self._dnd_overlay is not None:
            try:
                self._dnd_overlay.place_forget()
            except tk.TclError:
                pass
        if self._dnd_count_lbl is not None:
            try:
                self._dnd_count_lbl.place_forget()
            except tk.TclError:
                pass

    def _finish_drag(self, drag: dict, insert_at: Optional[int]):
        if self._drag is not drag:
            return
        self._drag = None
        self._dimmed_uids = set()
        self._clear_drag_visuals()
        self._stop_autoscroll()
        try:
            self.canvas.configure(cursor="")
        except tk.TclError:
            pass
        if insert_at is None:
            self._photos.clear()
            self.refresh_cards()
            return
        indices = drag["indices"]
        n_before = len(self.items)
        moving = [self.items[i] for i in indices]
        remaining = self._remaining(drag)
        insert_at = max(0, min(len(remaining), insert_at))
        new_order = remaining[:insert_at] + moving + remaining[insert_at:]
        new_positions = list(range(insert_at, insert_at + len(moving)))
        old_order_uids = [it.uid for it in self.items]
        self.items = new_order
        self.selected = {new_order[i].uid for i in new_positions}
        self._anchor = new_positions[0] if new_positions else None
        self._cursor = self._anchor if self._anchor is not None else 0
        changed = [it.uid for it in new_order] != old_order_uids
        self.rebuild_orders()
        if len(self.items) > 0:
            self.ensure_visible(new_positions[0]) if new_positions else None
        self._on_selection_change()
        if changed:
            self._on_order_change()

    def _maybe_autoscroll(self, event):
        if not self._can_scroll():
            self._auto_dir = 0
            self._stop_autoscroll()
            return
        ry = event.y_root
        top_ry = self.canvas.winfo_rooty()
        bottom_ry = top_ry + self.canvas.winfo_height()
        zone = theme.P(self.EDGE_ZONE)
        direction = 0
        if ry < top_ry + zone:
            direction = -1
        elif ry > bottom_ry - zone:
            direction = 1
        self._auto_dir = direction
        if direction != 0:
            if self._autoscroll_job is None:
                self._autoscroll_tick()
        else:
            self._stop_autoscroll()

    def _autoscroll_tick(self):
        if self._drag is None or self._auto_dir == 0:
            self._autoscroll_job = None
            return
        top = self.canvas.canvasy(0)
        self._scroll_to(top + self._auto_dir * theme.P(28))
        self._render_visible()
        # 用当前指针更新插入指示
        try:
            px = self.winfo_pointerx()
            py = self.winfo_pointery()
            cx = px - self.canvas.winfo_rootx() + self.canvas.canvasx(0)
            cy = py - self.canvas.winfo_rooty() + self.canvas.canvasy(0)
            drag = self._drag
            if drag is not None:
                insert_at = self._drop_insert_index(cx, cy, drag)
                if insert_at != drag["last_target"]:
                    drag["last_target"] = insert_at
                    self._draw_drop_indicator(insert_at, drag)
        except Exception:
            pass
        self._autoscroll_job = self.after(35, self._autoscroll_tick)

    def _stop_autoscroll(self):
        self._auto_dir = 0
        if self._autoscroll_job is not None:
            try:
                self.after_cancel(self._autoscroll_job)
            except Exception:
                pass
            self._autoscroll_job = None

    def cancel_drag(self):
        if self._drag is not None:
            self._finish_drag(self._drag, None)
