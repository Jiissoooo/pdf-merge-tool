"""PDF 引擎：读取、加密检测、页面缩略图渲染、合并导出。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable, Optional

import pymupdf
from PIL import Image


class PdfError(Exception):
    """PDF 相关错误基类。"""


class PdfOpenError(PdfError):
    """无法打开 / 已损坏的文件。"""


class PdfPasswordError(PdfError):
    """需要密码或密码错误。"""


@dataclass
class PdfSource:
    """一个已校验可读的 PDF 文档（页引用共享同一 Source）。"""

    path: str
    password: Optional[str] = None
    page_count: int = 0
    uid: int = 0
    _encrypted: bool = False

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    def open_doc(self) -> "pymupdf.Document":
        doc = pymupdf.open(self.path)
        if doc.needs_pass:
            if not self.password or not doc.authenticate(self.password):
                doc.close()
                raise PdfPasswordError("文档已加密，需要密码")
        return doc


def normalize_pdf_path(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def is_pdf_file(path: str) -> bool:
    return path.lower().endswith(".pdf") and os.path.isfile(path)


def open_pdf(path: str, password: Optional[str] = None) -> "pymupdf.Document":
    """打开并完成密码验证，失败时抛出 PdfOpenError / PdfPasswordError。"""
    if not os.path.isfile(path):
        raise PdfOpenError("文件不存在")
    try:
        doc = pymupdf.open(path)
    except Exception as exc:  # noqa: BLE001
        raise PdfOpenError(f"无法打开文件：{exc}") from exc
    if doc.needs_pass:
        if password is None:
            doc.close()
            raise PdfPasswordError("PASSWORD_REQUIRED")
        if not doc.authenticate(password):
            doc.close()
            raise PdfPasswordError("密码错误")
    if not doc.is_pdf:
        doc.close()
        raise PdfOpenError("不是有效的 PDF 文件")
    if doc.page_count <= 0:
        doc.close()
        raise PdfOpenError("PDF 中没有任何页面")
    return doc


def probe_document(path: str, password: Optional[str] = None) -> PdfSource:
    """探测文件并返回 PdfSource；需要密码时抛出 PdfPasswordError('PASSWORD_REQUIRED')。"""
    doc = open_pdf(path, password)
    try:
        return PdfSource(
            path=os.path.abspath(path),
            password=password,
            page_count=doc.page_count,
            _encrypted=bool(password),
        )
    finally:
        doc.close()


def render_thumbnail(
    doc: "pymupdf.Document",
    page_index: int,
    box_w: int,
    box_h: int,
) -> Image.Image:
    """把指定页渲染为适配 box_w x box_h 的 RGBA 缩略图。"""
    page = doc.load_page(page_index)
    rect = page.rect
    pw, ph = max(1.0, rect.width), max(1.0, rect.height)
    scale = min(box_w / pw, box_h / ph)
    scale = max(scale, 0.01)
    matrix = pymupdf.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=matrix, alpha=False)
    mode = "RGB" if pix.n == 3 else ("RGBA" if pix.n == 4 else "L")
    img = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    # 页面渲染尺寸可能因取整略有偏差，再次限制到 box
    if img.width > box_w or img.height > box_h:
        img.thumbnail((box_w, box_h), Image.LANCZOS)
    return img


def merge_pages(
    items: list[tuple[PdfSource, int]],
    out_path: str,
    *,
    progress: Optional[Callable[[int, int], None]] = None,
    cancelled: Optional[Callable[[], bool]] = None,
    title: Optional[str] = None,
) -> int:
    """按给定 (源, 页索引) 顺序合并并写入 out_path，返回总页数。"""
    if not items:
        raise PdfError("没有可合并的页面")
    out_path = os.path.abspath(out_path)
    out_dir = os.path.dirname(out_path)
    if not os.path.isdir(out_dir):
        raise PdfError("输出目录不存在")
    base_name = os.path.splitext(os.path.basename(out_path))[0]
    tmp_path = os.path.join(out_dir, f".~{base_name}.{os.getpid()}.tmp.pdf")

    out = pymupdf.open()
    opened: dict[int, "pymupdf.Document"] = {}
    total = len(items)
    try:
        for i, (src, page_idx) in enumerate(items):
            if cancelled and cancelled():
                raise PdfError("已取消合并")
            doc = opened.get(src.uid)
            if doc is None:
                doc = src.open_doc()
                opened[src.uid] = doc
            if page_idx < 0 or page_idx >= doc.page_count:
                raise PdfError(f"页面不存在：{src.name} 第 {page_idx + 1} 页")
            out.insert_pdf(doc, from_page=page_idx, to_page=page_idx, links=True, annots=True)
            if progress:
                progress(i + 1, total)
        if out.page_count == 0:
            raise PdfError("合并结果为空")
        try:
            md = out.metadata or {}
            md["title"] = title or md.get("title") or base_name
            md["producer"] = "PDF合并工具"
            out.set_metadata(md)
        except Exception:  # noqa: BLE001
            pass
        out.save(tmp_path, garbage=3, deflate=True, clean=False)
        out.close()
        out = None
        os.replace(tmp_path, out_path)
        return total
    except PdfError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise PdfError(f"合并失败：{exc}") from exc
    finally:
        if out is not None:
            try:
                out.close()
            except Exception:  # noqa: BLE001
                pass
        for doc in opened.values():
            try:
                doc.close()
            except Exception:  # noqa: BLE001
                pass
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
