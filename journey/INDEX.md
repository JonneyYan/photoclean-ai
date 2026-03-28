# photoclean-ai 开发旅程

> 从 0 到 1 用 AI 构建一个照片智能清理工具的完整记录
>
> 项目：photoclean-ai
> 开始时间：2026-03-28
> 技术栈：Python · osxphotos · OpenCV · Ollama (llava:7b) · AppleScript

---

## 记录索引

<!-- 使用 /log-journey 自动追加 -->

### 2026-03-28

- [初始] milestone: 项目立项，确定技术方案——本地 AI（Ollama llava:7b）+ 算法过滤两阶段处理 5000 张照片+视频
- [初始] decision: 选择 osxphotos 读取照片路径 + AppleScript 创建相册，规避 macOS 26.x 兼容性问题
- [初始] insight: macOS 26.3 上 osxphotos 对相册写操作支持不完整，改用 AppleScript 做最终操作更可靠
- [初始] ai-feedback: llava:7b 在 M2 Pro 16GB 上运行流畅，5000 张两阶段处理预计 1.5-2 小时，成本接近 $0
