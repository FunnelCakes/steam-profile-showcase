# 从素材筛背景

先选定主体图，再用 catalog.py 缓存候选，见 [catalog.md](catalog.md)。下列命令从 Skill 根目录运行，文件路径换成项目实际路径，输出目录请用空目录。排序在本地进行，依赖 NumPy、Pillow。视频抽帧需要 PyAV。

```powershell
python -B scripts/rank.py subject.png catalog.json --out study-01 --top 12
$rank = Get-Content -Raw -Encoding UTF8 study-01/ranked.json | ConvertFrom-Json
$images = ($rank.top | Where-Object { $_.source } | Select-Object -First 6 -ExpandProperty id) -join ','
$videos = ($rank.top | Where-Object { $_.video } | Select-Object -First 2 -ExpandProperty id) -join ','
if ($images) { python -B scripts/catalog.py fetch catalog.json --kind image --ids $images }
if ($videos) { python -B scripts/catalog.py fetch catalog.json --kind video --ids $videos }
python -B scripts/rank.py subject.png catalog.json --out study-02 --top 12
```

- 用 `--focus 0.32,0.05,0.78,0.92` 把计分对象限定在纠正 EXIF 方向后的主体框，依次为左、上、右、下的比例。横图带大片天空、字幕或多人时先目测坐标。透明底像素会被忽略。动图主体只取首帧，必要时先挑代表帧。
- `--origin 495,256 --size 630,944 --profile-width 976` 是一组桌面示例。原点相对背景左上角，默认横坐标为背景中心减 465。普通双图用包含间隙的总宽和实际高度。宽度小于等于资料区、没有可见接缝或需平铺的纹理应单独检查。仅在用户明确限定背景类型时加 `--motion static` 或 `--motion animated`。
- `ranked.json` 中 `coverage` 是商店列表覆盖范围。实际比对数量为 `counts.image + counts.thumb + counts.video`。同时说明未缓存、排除和无法读取的数量。图像路径相对于输入的 catalog.json 所在目录。全店列表完整也可能只比过少量缩略图。按需扩充样本和风格词，再次排名。
- 每侧可见区域与主体的色彩相似度各占 29%，两个竖接缝与素材边缘的色彩相似度占 25%，两侧协调程度占 8%，低杂乱度占 9%。色彩特征包括 Lab 色相、强调色、亮度、对比和色度。分数用于初筛，费用、持有状态、游戏库不参与打分。
- `contact.jpg` 只模拟前 24 名的配色与遮挡，编号对应 `top`。检查相同标题的不同物品 ID、额外角色抢镜、主题语义、亮点位置和标题可读性。动态候选最多采五帧，对照图只展示首帧。对 `thumbnail_estimate`、`fallback`、`motion_unchecked`、`seam_changes` 取真实原图或视频复核。对 `dark_sides`、`dark_seams`、`extends_beyond_texture` 检查暗区、边界及底部衔接。选出最合适的背景生成整页模拟。候选接近时可做并排预览。
