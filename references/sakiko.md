# 小祥《黒のバースデイ》案例

只用于复现用户原来提供的素材和研究局部设计。示例没有捆绑作品、字体、背景视频或账号信息。新项目勿照搬人物轮廓、文字、颜色、价格或持有状态。

| 旧项目步骤 | 现在的入口 |
| --- | --- |
| `shopget.py`、`rget.py` 的素材检索 | `scripts/catalog.py` 对接整个公开背景目录，`rank.py` 做视觉比对。移除旧账号的游戏列表筛选。 |
| `make.py` 的等比取样和日文金属字 | `examples/sakiko/poster.py` 保留原图边花、布幔、月亮、日文字形位置、装饰及三倍采样。 |
| `design.py`、`finish.py` 的多层排版、保护区、分割 | `scripts/compose.py` 与 `render.py` 提供归一化裁片、蒙版、多边形、图层、描边渐变标题和可配置切口。 |
| `sparkcut.py` 与 `motion1.py` | `examples/sakiko/replay.py` 保留原素材专属的发丝、衣摆、呼吸、眼睑、花瓣、星盘和标题高光。通用的背景取样与灯光在 `compose.py`。 |
| `wrap.py` 与检查脚本 | `scripts/gifpack.py` 提取稳定调色板、变化阈值和循环差分编码，按本次素材学习颜色。`verify.py` 校验文件与几何。 |
| `sim.py`、`prep.py`、`deliverSP.py` 的预览 | `assets/preview.html` 内嵌最终文件与视频，`capture.py` 生成浏览器实拍的本地模拟截图。移除用户身份、旧链接和硬编码目录。 |

## 复现

在本技能根目录运行。`$job` 是新工作目录，`$original` 是用户提供的原始 1672×941 PNG，`$poster` 是曾确认的 630×900 排版 PNG，`$video` 是原始 1920×1080 Red Sparks WebM，`$fonts` 指向已有获许可的字体目录。路径都由调用方提供。

```powershell
# 已有批准的海报时直接跳过这一段
$poster = Join-Path $job "poster.png"
python -B examples/sakiko/poster.py --original $original --fonts $fonts --out $poster
```

字体文件为 `yumindb.ttf`、`GARA.TTF`。不同版本的字体、栅格化库、PNG 编码器可能改变文件摘要。案例入口只接受原版数据以防套错位置。缺少相同版本时优先用保留的海报。任意新图走 [通用配置](render.md)。

```powershell
$case = Join-Path $job "case-01"
python -B examples/sakiko/replay.py --original $original --poster $poster --video $video --out $case
python -B scripts/verify.py "$case/recipe.json" "$case/review"
python -B scripts/capture.py "$case/review" --out "$case/simulation.png"
```

旧案实际选中的 [Red Sparks](https://store.steampowered.com/points/shop/app/601220/reward/104050) 是应用 601220 下的奖励 104050。同名物品存在，用应用、奖励 ID 和素材摘要复核。已有文件时不重复下载。缺少时先按 [目录说明](catalog.md) 查 `Red Sparks`，确认 ID 后只取对应视频。只读检索不会兑换。

本版从背景位置 [495,256] 开始截取宽 630、高 824 的活动区域，其下延伸页面底色。原海报垂直偏移 22。背景 75 帧 3 秒，角色循环 150 帧 6 秒，25 fps，导出 630×944。缩图、面板透明度、背景位置和文件预算都仅代表该案例。当前编码器重新选色，结果可能与旧 GIF 字节不同。

若要原样预览已有 GIF，请用 `precomposed=true`、`mode=animated`，将 `image` 设为实际原文件。仅当确认接受新的成品版本后再考虑部署。本例不承担 Steam 上传或修改。
