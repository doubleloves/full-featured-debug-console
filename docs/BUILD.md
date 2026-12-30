# 构建与复现

环境：macOS（Microsoft Edge headless）、Python 3（PyMuPDF、openpyxl）。依赖不随仓库提供，按需安装：

```bash
python3 -m pip install --user pymupdf openpyxl
```

## BOM

```bash
python3 docs/gen_bom_v092.py
# 输出 out/UDB-1_关键BOM_v0.9.2.xlsx / .csv（34 行）
```

## 图

```bash
python3 docs/gen_figures_v092.py
# 输出 out/figures/fig9b_mechanical_180x120.{svg,png}
#      out/figures/fig9c_display_standoff_side.{svg,png}
```

生成当前 UI 概念图：

```bash
python3 docs/gen_figures_v09.py
# 输出 out/figures/fig9a_ui_dashboard.{svg,png}
```

## PDF（当前交付物）

先用 Microsoft Edge headless 打印 HTML：

```bash
"/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge" \
  --headless --disable-gpu --no-pdf-header-footer \
  --print-to-pdf=out/UDB-1_升级基线_v0.9_raw.pdf \
  "file://$(pwd)/docs/report_v0.9.html"

"/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge" \
  --headless --disable-gpu --no-pdf-header-footer \
  --print-to-pdf=out/UDB-1_机械接口_v0.9.2_raw.pdf \
  "file://$(pwd)/docs/mechanical_v0.9.2.html"
```

然后对 raw PDF 做最终化：加 running header/footer、页码、书签（PyMuPDF），并删除 raw 文件。当前两个 PDF 的页眉/页脚/书签结构为：

- `UDB-1_升级基线_v0.9.pdf`：14 页，31 个书签；章节目录从 01–08 和 A，页脚 `Page N of 14`。
- `UDB-1_机械接口_v0.9.2.pdf`：5 页，10 个书签；章节 01/02，页脚 `Page N of 5`。

> 仓库未包含 PDF 最终化的独立脚本（当前工作流为本次交付时的 PyMuPDF 内联后处理）；如果需要 CI/一键重建，可把最终化逻辑抽成 `scripts/finalize_pdf.py`。BOM/图/HTML 源与原始打印流程可直接复现；最终 PDF 是上述后处理后的版本。

## 当前基线校验

- v0.9 功能/UI：14 页，31 书签；2.0″ TFT、2A/3A、0–30V/5A、1.2V、全双工。
- v0.9.2 机械：5 页，10 书签；4×M3、3+2 香蕉、显示螺柱 H=10mm。
- v0.9.2 BOM：34 行；连接器行 5×香蕉 3+2；结构行 4×M3/8mm/164×104；新增显示安装件。
