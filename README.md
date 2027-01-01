# video2doc

将文档滚动录屏还原为按阅读顺序排列的图文文档。原始视频保留在本地，只在明确授权后把选中的截图交给 DeepSeek Vision 识别。不需要本地 AI 模型、数据库、服务或前端。

## V0.1 快速开始

建议 Python 3.10–3.12。

```bash
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# Linux / macOS
# source .venv/bin/activate
pip install -r requirements.txt
```

先在完全离线模式抽帧，检查是否选得合理：

```bash
python main.py --input sample.mp4 --output output/preview --dry-run
```

确认有权将截图发送给模型服务之后，设置环境变量。不要把 API Key 填入代码或提交至 Git。

```powershell
$env:DEEPSEEK_API_KEY = "你的 API Key"
python main.py --input sample.mp4 --output output/sample --allow-cloud
```

macOS/Linux 下可通过 `export DEEPSEEK_API_KEY="你的 API Key"` 设置变量。

默认使用官方 DeepSeek Vision 的 OpenAI 兼容接口（`https://api.deepseek.com/v1`、`deepseek-flash`）。参见 [DeepSeek Vision API 文档](https://api-docs.deepseek.com/guides/vision/)。可用环境变量 `DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL` 或命令行参数指定其他兼容的图像输入接口；接口所用凭据需与目标服务匹配。

## 输出

```
output/sample/
├── document.md      # 图文混排的 Markdown
├── document.html    # 本地打开的 HTML
├── assets/          # 裁剪出的图片和视频截图
├── metadata.json    # 时间戳、坐标、识别块、错误、API 用量
└── cache/           # 按图像内容缓存的识别结果（含原文）
```

每个视频使用新的输出目录；同一个视频重试可以复用相同目录及缓存。离线预览仅生成 frames/ 与 metadata.json。

## 命令选项

| 参数 | 默认值 | 用途 |
| --- | --- | --- |
| --input | 必填 | 本地视频路径 |
| --output | output | 输出目录 |
| --dry-run | 关闭 | 不联网，仅抽帧 |
| --allow-cloud | 关闭 | 有权上传截图时显式开启 API 识别 |
| --interval | 0.5 秒 | 检查帧间隔 |
| --threshold | 0.025 | 最小变化像素比例 |
| --max-gap | 8 秒 | 已变化画面长时间不稳定时强制选帧 |
| --max-frames | 200 | 限制选帧数，通常每帧一次 API 请求，异常可能重试 |
| --roi | 整幅画面 | 文档区域，格式 left,top,right,bottom，范围 0–1000 |
| --base-url | 官方 API | 兼容的视觉接口地址 |
| --model | deepseek-flash | 支持视觉输入的模型 |

示例：屏蔽文档左侧目录、顶部浏览器工具栏。

```bash
python main.py -i sample.mp4 -o output/sample --roi 200,100,1000,1000 --allow-cloud --max-frames 80
```

## 原理

1. OpenCV 顺序扫描录屏，比较低分辨率灰度帧，仅保留显著变化且趋于稳定的截图，降低 API 请求数。
2. Vision 模型逐帧输出 JSON 文档块、归一化 bbox、原文、图片/视频描述；不上传整段视频。
3. bbox 映射至原始截图坐标，按原分辨率保存媒体裁剪。
4. 通过文本相似度与图片差分哈希对最近的文档内容做局部重叠合并，按识别阅读顺序组织。
5. 输出 Markdown、转义后的 HTML 和可追溯 metadata。API 失败时保留已识别部分并标记错误。

## 限制与注意

- 初版以阅读顺序和内容为核心，不保证像素级复刻复杂多栏、跨屏图片、表格或超长段落；暂不做跨帧拼图、播放视频重建。
- 视频只保留静态截图及描述；不恢复音频、原视频文件。
- 滚动时若页面从未稳定停留，可能遗漏内容；建议慢速滚动并短暂停留。初始阈值须按实际录屏调整。
- bbox 取决于模型定位精度，实际私有文档与真实 DeepSeek 识别效果仍须联调。
- 录屏、截图、缓存、输出均可能包含敏感信息；仅对有权处理并获准上传至所选 API 的内容开启 --allow-cloud。缓存也应当按敏感文件处理。API 可能计费。
- 本地代码测试使用合成视频和模拟 API，不代表真实识别准确率。

## 版本管理

每个可运行版本更新 CHANGELOG.md 和 Python 版本号，并提交 Git、创建版本 tag。同步到 GitHub 后再标记为已发布；不提交录屏、缓存、输出、凭据或个人文档。

测试：`python -m unittest discover -s tests -v`
