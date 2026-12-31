# Steam Profile Showcase

[![MITNC-1.0 - No Claude](https://img.shields.io/badge/MITNC--1.0-No%20Claude-red.svg)](LICENSE)

[English](README.en.md) · [运行离线示例](#运行离线示例) · [在 Codex 中使用](#在-codex-中使用) · [制作自己的展柜](#制作自己的展柜) · [MITNC-1.0](LICENSE)

用一张图做 Steam 个人资料艺术作品展柜。工具会从点数商店的公开背景中筛选候选，把作品对准背景上的实际位置，导出 PNG 或循环 GIF。打开本地 HTML 就能检查整页效果，包括展柜外侧的背景、右栏和主副图之间的间隙。

**先预览，再决定是否发布。** Python 命令行工具不登录 Steam、不兑换物品、不上传文件。配合 Codex 使用时，每次改稿都会重新展示预览，等待你确认。

![Orbit 本地模拟。横跨画面的弧线从左侧背景延伸进中央展柜，再穿过右侧资料栏。](docs/orbit-preview.png)

*运行下方示例即可复现。沿着左右两侧的弧线检查对齐，切换「模拟限高 630」查看长图被缩小后的差异。Orbit 是程序生成的测试图，截图为本地模拟。*

## 运行离线示例

需要 Git 和 Python，建议新环境使用 Python 3.12 或 3.13。已有 Python 环境也可以直接安装 [依赖](requirements.txt)。下面的命令在仓库根目录运行，无需 Steam 账号、API 密钥或额外素材。

```sh
git clone https://github.com/FunnelCakes/steam-profile-showcase.git
cd steam-profile-showcase
python -m venv .venv
```

在 PowerShell 中执行 `.\.venv\Scripts\Activate.ps1`，在 macOS 或 Linux 中执行 `source .venv/bin/activate`。系统只提供 `python3` 时，用它创建虚拟环境。

```sh
python -m pip install -r requirements.txt
python examples/demo.py --out out/orbit
python scripts/verify.py out/orbit/recipe.json out/orbit/review
```

双击打开 **`out/orbit/review/preview.html`**。媒体已经嵌入页面，可以断网查看。点「原大 100%」检查边缘。在同一目录还可以找到成品 `main.png` 和记录尺寸、文件摘要、警告的 `review.json`。

试试双图动效。输出目录需用新名称，避免覆盖已审阅的版本。

```sh
python examples/demo.py --out out/orbit-motion --split --animated
```

打开 `out/orbit-motion/review/preview.html`，可看到两个交替明灭的光点。对应的 `main.gif` 和 `right.gif` 由同一组帧切出，逐帧时长相同。

## 在 Codex 中使用

将完整仓库放到 [Codex 技能目录](https://developers.openai.com/codex/skills/)。个人使用放在 `~/.agents/skills/steam-profile-showcase/`，单个项目使用放在项目的 `.agents/skills/steam-profile-showcase/`。目录下应直接看到 [SKILL.md](SKILL.md)。只选一处安装，并让 Codex 使用已安装依赖的 Python 解释器。

下面两种请求都可以直接发给 Codex。

> $steam-profile-showcase 用我附的横图做动态长展柜。保留人物比例，从整个点数商店挑三个背景，先给我看完整主页预览。

> $steam-profile-showcase 我只有「深海与月光」这个主题。先找许可清楚的主图，给出来源，再找合适的静态背景。我要普通双图。

有图时从图出发。只有主题时，由具备联网能力的助手先查图源和使用条件，再匹配背景。只给背景时会先询问你想展示的主体。命令行渲染器直接使用本地素材，主题检索由助手完成。

## 制作自己的展柜

### 1. 挑选真实背景

将你的主图放在 `out/job/subject.png`。以下步骤需要联网，只有背景目录和公开媒体请求会发往 Steam。主图分析在本机完成。

```sh
python scripts/catalog.py scan out/job/catalog.json
python scripts/catalog.py fetch out/job/catalog.json --kind thumb --limit 48
python scripts/rank.py out/job/subject.png out/job/catalog.json --out out/job/shortlist --top 12
```

查看 `shortlist/contact.jpg` 的编号，在 `shortlist/ranked.json` 里找到对应的 `id`、商品页和分数。优先看两翼能露出多少、边缘颜色能否衔接、亮点会不会抢主体。再核对该账号的持有状态、点数和兑换条件。

- `scan` 默认遍历[点数商店的公开个人资料背景](https://store.steampowered.com/points/shop/c/backgrounds)，不按玩过的游戏过滤。中断后重复执行可续扫。只试一页可加 `--pages 1`。
- `fetch` 按批缓存。可追加 `--match moon --match 月` 扩充相关样本。`rank` 仅给缓存成功的候选做视觉评分。`coverage` 表示目录进度，`counts` 表示实际看图量。
- 用 `fetch … --kind image --ids 奖励编号` 取得全尺寸图，动态项另用 `--kind video` 取得视频。目录中的 `image_path` 和 `video_path` 相对目录文件。详见 [目录检索](references/catalog.md) 和 [视觉评分](references/ranking.md)。

### 2. 选布局，测起点

| 布局 | 常用桌面起点 | 输出 |
| --- | --- | --- |
| `featured` 精选艺术作品 | 宽 630 px，高度按构图决定 | `main` |
| `split` 普通艺术作品 | 画布宽 615 px，取左 506 px，跳过 9 px，再取右 100 px | 等高的 `main` 与 `right` |

这些是可调的起点。`origin` 是作品左上角减去背景实际绘制区域左上角，以 CSS 像素计。切换主题、改变展柜顺序或背景缩放后要重新测量。[测量说明](references/measure.md) 提供截图法和只读脚本。

### 3. 渲染并核验

把已选的全尺寸背景放在 `out/job/background.jpg`，将以下配置保存为 `out/job/v01.json`。路径相对配置文件。示例按一张竖图排版，横图建议用多层裁片重新构图。

```json
{
  "name": "Moonlight",
  "image": "subject.png",
  "background": "background.jpg",
  "layout": "featured",
  "mode": "static",
  "origin": [495, 256],
  "height": 900,
  "layers": [
    {"fit": "contain", "box": [0.02, 0.04, 0.98, 0.96], "feather": 24}
  ]
}
```

```sh
python scripts/render.py out/job/v01.json --out out/job/v01
python scripts/verify.py out/job/v01.json out/job/v01
```

用 `preview.html` 审阅成品，记录终端打印的 `Review ID`。改稿时保留旧配置，另存 `v02.json`，输出到 `v02`。再次核对版本时给 `verify.py` 传入 `--expected` 和当时的编号。需要整页截图可用已安装的 Chromium 系浏览器执行 `python scripts/capture.py out/job/v01 --out out/job/v01.png`。

[完整参数](references/render.md) 涵盖蒙版、局部裁切、渐变标题、光效、视频取样和 GIF 体积预算。[小祥案例](references/sakiko.md) 记录了日文标题、局部动效和背景衔接的实现。专用脚本依赖原始素材和字体，仓库不分发这些文件。

## 常见问题

**为什么本地是 630×944，主页却只有约 420×630？**

如果展示区域限高 630，等比缩小后就可能出现这个尺寸。先查访客实际看到的内容框和加载图片的尺寸。预览里切换限高仅用于对照，无法改变 Steam 的处理方式。[配置与验收](references/deploy.md)

**动态背景能一直跟 GIF 同步吗？**

浏览器会分别加载背景视频和作品。用整周期制作循环，再拖动预览里的背景时间轴，检查不同步时的接缝。透明侧栏也取决于实际装备的主题。

**分享预览前要注意什么？**

HTML 包含完整的背景和成品，文件可能保留元数据。配置与核验记录可能包含文件名或本机路径。请保留私人项目目录，确认素材许可和作者声明后再发布作品。

## 测试与许可

运行 `python -m unittest discover -s tests -v` 可离线检查像素切分、GIF 时序、版本校验与候选排序。

本项目代码和文档采用 [MITNC-1.0（MIT + NO CLAUDE）许可](LICENSE)。第三方作品、字体、Steam 背景及商标的权利归相应权利人所有。本项目独立开发，与 Valve 无隶属关系。
