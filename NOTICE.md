# Notice / 使用边界

- 本仓库原创代码、脚本与设计文档采用 **MIT License**，见 [LICENSE](LICENSE)。
- `research/refs/` 下的第三方 datasheet / 应用笔记版权属于各自厂商，**不在 MIT License 覆盖范围内**；仅供内部参考，如再分发请先核对原始许可。

- UDB-1 为设计基线/工程样机阶段文档，**不是经过认证的量产产品**；电气、热、安规、EMC、机械与软件性能需以最终器件、实时询价和 EVT 实测为准。
- 第三方名称、商标与数据手册属于各自权利人：ISOUSB211 / SDAA460（Texas Instruments）、USB2517（Microchip）、FT4232H（FTDI）、GL852G（Genesys Logic）、ADM3491（Analog Devices）、TXU/TCA/TPS 系列（TI）等。
- 第三方 datasheet / 应用笔记版权属于各自厂商，随本仓库归档在 `research/refs/`，仅供内部参考；原始文档请从厂商官网获取。调研笔记中的型号/价格/结论仅供选型参考，不构成供货或性能保证。
- 外壳、目标板与外部接线涉及高压/大电流/隔离安规；实际使用请按最终系统的工作电压、污染等级与隔离要求评估。

## Third-party code: 5x7 font

`firmware/src/ui_font.h` derives the classic 5x7 fixed-space bitmap glyph table
from [Adafruit GFX Library](https://github.com/adafruit/Adafruit-GFX-Library)
`src/glcdfont.c` (ASCII 0x20–0x7E subset) under the BSD 2-Clause License. The
font table is data only; the surrounding `ui.c` / `ui.h` code is original MIT
project code.

```text
BSD 2-Clause License

Copyright (c) 2012 Adafruit Industries.  All rights reserved.  SPDX-License-Identifier: BSD-2-Clause

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

- Redistributions of source code must retain the above copyright notice,
  this list of conditions and the following disclaimer.
- Redistributions in binary form must reproduce the above copyright notice,
  this list of conditions and the following disclaimer in the documentation
  and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
POSSIBILITY OF SUCH DAMAGE.
```
