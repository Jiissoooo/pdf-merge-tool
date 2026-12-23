# PDF 合并工具

单文件 Windows 桌面软件，用于把若干个 PDF 合并成一个：
添加 PDF → 预览缩略图 → 拖拽缩略图调整页面顺序 → 合并导出。

标题栏左上角带彩虹流光署名：`@copyright 她们叫我涵涵姐`（界面常规字体，彩虹渐变动画，非艺术字）。

![主界面](docs/preview.png)

![拖拽排序](docs/preview-drag.png)

## 下载

- 单文件版：[Releases](https://github.com/Jiissoooo/pdf-merge-tool/releases/tag/v1.0) 里的 `PDF-Merge-Tool.exe`（约 33 MB，免安装；把 PDF 拖进窗口即可添加）。
- 也可以从源码运行（见下）。

## 功能

- **添加 PDF**：「＋ 添加 PDF」可多选文件；支持把多个 PDF 或文件夹直接拖进窗口；自动跳过非 PDF 文件并提示。
- **加密 PDF**：打开时自动弹窗要求输入打开密码（支持 AES 加密文档）。
- **缩略图预览**：每页实时渲染缩略图，左上角显示合并后的顺序编号。
- **拖拽排序**：按住缩略图拖到目标位置即可调整顺序，多选后可整组拖拽；拖到列表上下边缘会自动滚动，并显示插入位置指示线。
- **选择**：单击选中，`Ctrl+单击` 加选/取消，`Shift+单击` 连选，`Ctrl+A` 全选，空白处拖拽框选。
- **编辑**：`Delete` / `Backspace` 删除所选页，「反转顺序」一键倒序，「清空」清空列表。
- **合并导出**：「合并并保存…」选择保存位置，进度条显示进度，可取消；完成后可打开文件或打开所在文件夹。
- **自绘窗口**：无边框暗色标题栏，右上角 `—` 最小化、`×` 关闭；拖标题栏移动窗口，双击最大化/还原，拖边缘或右下角调整大小；支持系统 DPI 缩放（100%–150%）。

快捷键：`Ctrl+O` 添加、`Ctrl+S` 合并、`Ctrl+A` 全选、`Delete` 删除、`Esc` 取消拖拽/选择。

## 从源码运行 / 重新打包

环境要求：Windows 10/11 64 位、Python 3.12。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pymupdf==1.24.14 pillow pyinstaller tkinterdnd2

.\.venv\Scripts\python.exe tools\make_icon.py   # 生成 assets/app.ico（可选）
.\.venv\Scripts\python.exe src\main.py          # 直接从源码运行
.\.venv\Scripts\python.exe build.py             # 打包为 dist\PDF合并工具.exe
```

依赖版本：PyMuPDF 1.24.14、Pillow、tkinterdnd2 0.7.0、PyInstaller 6.x（本项目用 6.22.3 打包）。

## 目录结构

```
├─ src/
│  ├─ main.py               主窗口、自绘标题栏、工具栏、合并流程、缩略图线程池
│  ├─ theme.py              配色、字体、按钮 / 卡片 / 彩虹标题等 Pillow 渲染
│  ├─ widgets.py            图片按钮、细滚动条、模态 / 进度对话框
│  ├─ thumbnail_grid.py     缩略图网格：虚拟化渲染、滚动、选择、拖拽排序、外部文件拖入
│  └─ pdf_engine.py         PDF 读取、密码校验、缩略图渲染、合并导出
├─ assets/app.ico           程序图标（多尺寸）
├─ tools/                   图标生成、测试数据、自动化测试脚本
├─ docs/                    截图
├─ build.py                 PyInstaller 单文件打包脚本
└─ dist/PDF合并工具.exe      打包产物（也发布在 Releases）
```

## 说明

- 只处理页面级合并：按缩略图顺序把各页原样复制到新 PDF，保留页面内容、链接与注解。
- 使用 PyMuPDF（AGPL）进行 PDF 解析/渲染/保存；如需闭源分发请留意其许可。
