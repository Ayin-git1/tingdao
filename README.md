<div align="center">
  <img src="./assets/readme/app-icon-192.png" width="92" height="92" alt="听道 Folio 图标">
  <h1>听道 Folio</h1>
  <p>把声音，留成文字。本地优先的录音、转写与学习笔记工具。</p>
  <p>
    <a href="https://github.com/Ayin-git1/tingdao/releases"><img src="https://img.shields.io/badge/Version-v3.2.0.2-2B7FE0?style=flat" alt="Version v3.2.0.2"></a>
    <img src="https://img.shields.io/badge/Platform-macOS%20%C2%B7%20Windows-3B93F7?style=flat" alt="Platform macOS · Windows">
    <img src="https://img.shields.io/badge/Local--first-MLX%20%C2%B7%20Whisper-22B573?style=flat" alt="Local-first MLX · Whisper">
    <a href="./LICENSE"><img src="https://img.shields.io/badge/License-PolyForm--NC-E09119?style=flat" alt="License PolyForm-NC"></a>
    <a href="https://github.com/Ayin-git1/tingdao/stargazers"><img src="https://img.shields.io/github/stars/Ayin-git1/tingdao?style=flat&color=F45B4B&label=Stars" alt="GitHub Stars"></a>
    <img src="https://img.shields.io/badge/Privacy-No%20Telemetry-57606A?style=flat" alt="No Telemetry">
  </p>
  <p>
    <a href="#download">下载与安装</a> ·
    <a href="#features">核心功能</a> ·
    <a href="#guide">快速上手</a> ·
    <a href="#privacy">隐私与数据</a> ·
    <a href="#updates">v3.2.0.2 更新</a>
  </p>
</div>

<p align="center">
  <img src="./assets/readme/editorial-showcase.png" width="100%" alt="听见，即是留下。声音转瞬即逝，像风穿过林间。听道把它拓印在安静的纸页上，成为可以随时回放、检索、批注与重读的个人档案。">
</p>

> [!NOTE]
> **听道适用于 macOS 与 Windows**，可录制系统声音与麦克风声音，无需虚拟声卡；支持本地模型转写与可选远端 API 转写两套通路，深度集成「听 → 记 → 学」的知识掌握链路，服务于咨询服务、会议记录、私密会话与网课学习。

---

## <a id="download"></a>下载与安装

| 平台 | 系统要求 | 下载 |
| --- | --- | --- |
| **macOS（Apple Silicon）** | macOS 12.3+ | [tingdao_3.2.0.2_aarch64.dmg](https://github.com/Ayin-git1/tingdao/releases/download/v3.2.0.2/tingdao_3.2.0.2_aarch64.dmg) |
| **Windows（x64）** | Windows 10 / 11 | [tingdao_3.1.10.4_x64-setup.exe](https://github.com/Ayin-git1/tingdao/releases/download/v3.1.10.4/tingdao_3.1.10.4_x64-setup.exe) |

- **让 Agent 帮你安装**：告诉 Agent：
  ```powershell
  读取 https://github.com/Ayin-git1/tingdao readme,从国内镜像源下载三款适合我[这里填 Mac或Windows]系统的模型，并检查运行环境，若缺少，也请你一并为我安装并配置。
  ```
- **macOS 首次打开**：将「听道.app」拖入「应用程序」。若系统提示无法验证开发者并建议「移到废纸篓」，请点「完成」后前往「系统设置 → 隐私与安全性」，拉到底部在听道提示旁点击「仍要打开」并验证密码即可。
- 安装包只含程序本体及 Windows 所需的 FFmpeg；Python 环境和模型需自行准备。系统声音采集使用系统自带能力（macOS ScreenCaptureKit / Windows WASAPI loopback）。

---

## <a id="features"></a>核心功能

| 模块 | 说明 |
| --- | --- |
| **录制与实时字幕** | 系统声音、麦克风或混合录音；录音中可随时切换来源、修改项目名称而不中断；支持暂停、继续和实时字幕。 |
| **实时纪要与伴随浮窗** | 升级为「档案耳卡」统一设计，支持「课堂（逻辑树，辅助/详细双风格）」与「会议（议题结论与待办清单）」双模式；可拆出为独立置顶悬浮窗，卡片支持拖拽叠放分组（每组最多 5 张）并随笔记包迁移。 |
| **本地与云端双通路** | macOS 使用 MLX Whisper，Windows 使用 faster-whisper / CTranslate2；可选云端上传转写或仅发送文字做精修与摘要，上传前二次确认。 |
| **文稿整理与复习** | 逐句时间戳与回放、说话人标记、AI 摘要与章节目录、时间线笔记（macOS 支持 iPhone 连续互通拍照插图）、划线摘录、间隔复习打卡与「总复习」、看稿配乐。 |
| **长文稿与项目管理** | 9 小时以上长逐字稿流畅打开与跳转；支持搜索、排序、分组、归档、多选快捷键与完整笔记包（zip）导入导出。 |
| **个性化外观** | 浅色、深色与跟随系统外观；预设及自定义主题色（默认清透晴蓝）、字号行距与辅助功能独立开关。 |

---

## <a id="guide"></a>快速上手

> [!TIP]
> 第一次打开听道时，项目栏会自动带有一份「听道使用说明」（本身就是一份带录音的文稿），下面的操作都能直接试完再归档或删掉。Windows 上把 `⌘` 换成 `Ctrl`，`⌥` 换成 `Alt`。

**录音时**

- <kbd>⌘⇧R</kbd> 开始或结束录音；录到一半可换来源或重命名而不中断。
- 点录音工具条右侧星标展开「实时纪要」，随时切换「课堂 / 会议」模式，也可拆出为独立悬浮窗。
- <kbd>⌘N</kbd> 记一句笔记（按回车保存时间点）；<kbd>⌘F</kbd> 查找实时前文；<kbd>⌘⇧P</kbd> 在 macOS 上用 iPhone 直接拍照插入。

**看稿时**

- 点任意段落从该处播放；<kbd>Space</kbd> 暂停，<kbd>↑</kbd> <kbd>↓</kbd> 跳句，按住 <kbd>→</kbd> 临时两倍速。
- 双击就地改字；<kbd>⌘Z</kbd> / <kbd>⌘⇧Z</kbd> 撤销与重做（覆盖改字、格式、图片挪动缩放）。
- 选中文字弹出工具栏（加粗、下划线、文字/背景色、引用到笔记）；<kbd>⌘/</kbd> 查看全部快捷键。

**文稿里的图片**

<p align="center"><img src="./assets/demo/note-images/drop-zones.png" width="680" alt="图片拖到某一段上时：落在上沿或下沿单独占一行，落在左侧或右侧靠边并让文字绕排"></p>

- 拖到段落上沿/下沿单独占一行，拖到左/右侧靠边让文字绕排；右下角手柄可缩放，双击用系统看图软件打开。

---

## <a id="privacy"></a>隐私与数据

- 默认纯本地运行，无账号或遥测；本地模式下录音和模型处理不离开电脑。
- 启动后默认仅向 GitHub Release 读取公开版本信息、不上传任何数据，可在「设置 → 关于」关闭。
- 数据默认保存在系统「文档」目录下的 `transcripts/`（可通过环境变量 `TINGDAO_DATA` 自定义）；删除内容先移入系统回收站。
- 云端 API Key 在本机配置中加密保存；仅在云端模式确认上传后，音频或文字才会发送给所配置的第三方服务。

---

<details>
<summary><strong>展开查看：Windows 安装步骤（Python 环境与依赖）</strong></summary>

<br>

适用于 Windows 10/11 x64 安装版。先从 [Releases](https://github.com/Ayin-git1/tingdao/releases) 下载并安装听道，然后在 PowerShell 中准备 Python 环境：

```powershell
winget install --id Python.Python.3.10 --exact
py -3.10 -m venv "$env:USERPROFILE\tingdao-venv"
$python = "$env:USERPROFILE\tingdao-venv\Scripts\python.exe"
& $python -m pip install --upgrade pip
& $python -m pip install numpy requests sherpa-onnx pyaudiowpatch faster-whisper
```

Windows 安装版已包含 FFmpeg。下载 SenseVoiceSmall、Silero VAD 和 CTranslate2 格式 Whisper 模型后，在「设置 → 模型与服务 → 本地模型目录」填写路径即可。源码 zip 备用启动：`python app.py`。

</details>

<details>
<summary><strong>展开查看：推荐模型组合（阿里云百炼 DashScope）</strong></summary>

<br>

在「设置 → 模型与服务」中服务商选「Qwen百炼」，接口地址填 `https://dashscope.aliyuncs.com/api/v1` 并填入 API Key：

| 用途 | 设置项 | 模型名 | 深度思考 |
| --- | --- | --- | --- |
| 音频转写 | 转写模型名 | `paraformer-v2` | — |
| 文稿精修 | 文稿精修 | `qwen-long` | 关 |
| 摘要与章节目录 | 摘要目录生成模型 | `qwen3.8-flash` | 关 |
| 笔记 | 笔记模型 | `deepseek-v4.1-flash` | 开 |

</details>

<details>
<summary><strong>展开查看：运行依赖、工作方式与已知限制</strong></summary>

<br>

- **Python**：建议 3.10；**FFmpeg**：Windows 安装版已包含，macOS / 源码 zip 需自行安装并加入 `PATH`。
- **模型格式**：macOS 的 MLX 模型不能用于 Windows；Windows 需使用 CTranslate2 格式。
- **内部服务**：仅监听 `127.0.0.1`；处理缓存位于用户数据目录 `.cache/`。
- **已知限制**：Windows 录制中切换输出设备需重开录制；录制中调整输出音量仅支持 macOS；SenseVoice 不支持热词；同步云端转写需返回逐句时间戳。

</details>

---

## <a id="updates"></a>v3.2.0.2 更新（2026-12-15）

[下载 macOS Apple Silicon 安装包](https://github.com/Ayin-git1/tingdao/releases/download/v3.2.0.2/tingdao_3.2.0.2_aarch64.dmg)。本版本暂无 Windows 安装包，Windows 用户请继续使用 [v3.1.10.4](https://github.com/Ayin-git1/tingdao/releases/download/v3.1.10.4/tingdao_3.1.10.4_x64-setup.exe)。

- **全新品牌应用图标与默认主题**：采用 Apple Icon Composer 制作全新液态玻璃分层图标（浅色象牙暖瓷底 + 深色午夜蓝黑底），融合「d（道）」型双蓝听觉轮廓、圆孔金属麦尾蜂蜜金笔与珊瑚朱红 REC 点；软件默认主题色同步切换为清透晴蓝（`h:208, s:62, l:87`）。
- **人文拓印安装背景与 GitHub 原生风 README**：DMG 安装背景升级为纯白棉纸 + 黑墨自然叶脉拓印与声波引导排版；README 改用原生 Markdown 排版、Shields.io 状态徽章、折叠区块与原创年轮/声波转印展示卡。
- **延续 v3.2.0.1 功能**：实时纪要「档案耳卡」、纪要卡片拖拽叠放分组（最多 5 张、自动保存并随笔记包迁移）、全新书写笔实时状态动效、归档多选状态修复与长文稿流畅优化。

更早版本的更新说明见 [Releases 页面](https://github.com/Ayin-git1/tingdao/releases)。

---

## 许可

源码采用 [PolyForm Noncommercial License 1.0.0](./LICENSE)，仅限个人非商业使用；应表述为“源码公开”，不属于允许商业使用的 OSI 开源许可。第三方库、工具和模型各自遵循其上游许可，详见 [`THIRD-PARTY-NOTICES.md`](./THIRD-PARTY-NOTICES.md)。
