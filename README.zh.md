# photoclean-ai

> 适用于 macOS 的 AI 照片和视频库清理工具 — 完全本地运行，无需上传，无需订阅。

**photoclean-ai** 自动扫描你的 macOS 照片图库，识别低价值内容，并在 Photos.app 中创建分类「待删除」相册供你最终确认。你始终掌握控制权 — 无需确认，不会删除任何内容。

[English →](README.md)

---

## 功能特点

- **模糊检测** — 使用拉普拉斯方差标记失焦照片
- **重复检测** — 使用感知哈希（分桶策略，接近 O(n) 复杂度）查找近似重复照片
- **曝光异常检测** — 识别过暗或过曝的照片
- **截图检测** — 多维度判断，减少对真实照片的误判
- **短视频检测** — 标记少于 3 秒的误触录制
- **本地 AI 分析** — 使用 [Ollama](https://ollama.com) + `llava:7b` 对边界内容进行评分，包含4个维度的具体理由（人物 / 主体 / 拍摄意图 / 内容价值）
- **增量扫描** — SQLite 缓存让第二次运行只需数分钟
- **分类相册** — 按原因分别创建 Photos.app 相册（模糊、重复、曝光、截图、AI 低分……）
- **HTML 报告** — 含缩略图、评分和 AI 理由的可视化摘要
- **安全设计** — 只创建相册，需由你手动确认后再删除

## 系统要求

- macOS 13 Ventura 或更高版本（推荐 Apple Silicon）
- Python 3.10+
- [Ollama](https://ollama.com)（用于 AI 分析）

## 安装

```bash
# 1. 克隆仓库
git clone <repo-url>
cd photoclean-ai

# 2. 运行安装脚本（安装 Python 依赖 + 拉取 llava:7b 模型，约 4.5 GB）
bash setup.sh
```

## 使用方法

```bash
# 扫描并清理
bash run.sh

# 强制全量重新扫描（忽略缓存）
bash run.sh --clear-cache

# 从现有缓存重新生成分类相册（不重新扫描）
bash run.sh --reclassify
```

扫描结束后，打开 **Photos.app** 查看以下相册：

| 相册 | 内容 |
|------|------|
| To Delete - PhotoClean AI-Screenshots | 检测到的截图 |
| To Delete - PhotoClean AI-Duplicates | 近似重复照片 |
| To Delete - PhotoClean AI-Blurry | 失焦模糊照片 |
| To Delete - PhotoClean AI-Exposure | 曝光异常照片 |
| To Delete - PhotoClean AI-Short Videos | 短视频（误触录制） |
| To Delete - PhotoClean AI-AI Low Score | AI 评分低的照片 |

同时会生成一份 **HTML 报告**（`report.html`），含缩略图和详细理由。

## 配置

编辑 `config.yaml` 调整检测阈值：

```yaml
blur:
  threshold: 50        # 越低越严格（越多照片被标记为模糊）

duplicate:
  max_distance: 6      # 越高越宽松（更多相似照片被归为重复）

exposure:
  dark_threshold: 20   # 低于此亮度均值视为过暗
  bright_threshold: 245 # 高于此亮度均值视为过曝

video:
  min_duration: 3.0    # 短于此秒数的视频被标记为误触录制

ai:
  enabled: true
  model: "llava:7b"
  score_threshold: 0.5 # AI 评分低于此值的照片被标记

album_name: "To Delete - PhotoClean AI"
```

## AI 评分维度

AI 从 4 个维度评估边界照片：

| 维度 | 权重 | 判断问题 |
|------|------|----------|
| **人物（People）** | 35% | 有人、面孔或宠物吗？ |
| **主体（Subject）** | 30% | 有清晰的主体吗？ |
| **意图（Intent）** | 20% | 看起来是刻意拍摄的吗？ |
| **内容（Content）** | 15% | 内容有纪念价值或实用意义吗？ |

最终评分 = 加权求和。低于 `score_threshold`（默认 0.5）的照片被标记为低价值。

## 工作流程

```
照片图库
     │
     ▼
[1] 扫描（SQLite 直读 / osxphotos 备用）
     │
     ▼
[2] 算法过滤  ──────────────── 缓存（SQLite）
     │  • 模糊（拉普拉斯方差）          │
     │  • 重复（感知哈希）              │
     │  • 曝光（PIL）                   │
     │  • 截图（多维度判断）            │
     │  • 短视频                        │
     ▼
[3] AI 分析（Ollama llava:7b）
     │  • 对边界照片进行4维度评分
     ▼
[4] 创建分类相册（AppleScript）
     │
     ▼
[5] 在 Photos.app 中确认后手动删除
```

## 性能参考（M2 Pro，16 GB）

| 阶段 | 数量 | 时间 |
|------|------|------|
| 算法过滤（首次运行） | 5,000 张 | 约 10 分钟 |
| AI 分析（边界照片） | 约 500 张 | 约 30–60 分钟 |
| **首次运行合计** | 5,000 张 | **约 1–1.5 小时** |
| **后续运行** | 仅新增内容 | **约 2–5 分钟** |

## macOS 兼容性

| macOS | 状态 |
|-------|------|
| 15 Sequoia | ✅ 完全支持 |
| 16 Tahoe | ✅ 支持 |
| 13–14 | ✅ 完全支持 |

## 隐私说明

- 所有处理均在**本地设备**完成
- 照片不会离开你的 Mac
- 下载模型后无需网络、无需账号、无需 API Key

## 贡献

欢迎 PR！以下是可以改进的方向：

- [ ] 接入 Apple Vision Framework（更快的本地推理）
- [ ] SwiftUI / Electron 图形界面
- [ ] 通过 `rawpy` 支持 RAW 格式
- [ ] 基于个人偏好的学习优化

## 许可证

[MIT](LICENSE)
