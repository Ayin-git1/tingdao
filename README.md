<p align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="听道 Folio：本地优先的录音、转写与笔记工具，把声音留成文字，支持 macOS 和 Windows">
</p>

# 听道 · 本地录音与转写

<h2 id="overview"><img src="./assets/readme/badges/overview.svg" height="40" alt="概览"></h2>

听道适用于 macOS 与 Windows，可录制系统声音与麦克风声音。支持本地模型转写和远端api转写两套通路。支持生成笔记与文稿摘要。深度集成从听→学的知识掌握链路。听道服务于：咨询服务、会议记录、私密会话、网课学习等场景。

当前版本：**v3.2.0**　·　[本版更新](#updates)　·　[下载页面](https://github.com/Ayin-git1/tingdao/releases)　·　[PolyForm Noncommercial License](./LICENSE)

<h2 id="download"><img src="./assets/readme/badges/download.svg" height="40" alt="下载与安装"></h2>

- **让 Agent 帮你安装**：告诉 Agent
```powershell
读取 https://github.com/Ayin-git1/tingdao readme,从国内镜像源下载三款适合我[这里填 Mac或Windows]系统的模型，并检查运行环境，若缺少，也请你一并为我安装并配置。
```
- **macOS（Apple Silicon，macOS 12.3+）**：从 [Releases](https://github.com/Ayin-git1/tingdao/releases) 下载最新 DMG，将「听道.app」拖入「应用程序」。首次打开时，系统可能提示无法验证开发者并建议「移到废纸篓」，请不要移走，点「完成」后打开「系统设置 → 隐私与安全性」，拉到页面最底部，在听道的提示旁点击「仍要打开」，按提示输入密码验证，之后即可正常打开。
- **Windows 10/11 x64**：下载 [v3.1.10.4 Windows 安装包](https://github.com/Ayin-git1/tingdao/releases/download/v3.1.10.4/tingdao_3.1.10.4_x64-setup.exe) 并运行。安装器会在需要时下载 WebView2；Python 和模型需自行准备，见[运行依赖](#dependencies)和[Windows 安装步骤](#windows-setup)。
- 安装包只含程序本体及 Windows 所需的 FFmpeg；Python 环境和模型需自行准备。源码 zip 运行时仍需自行安装 FFmpeg。系统声音采集使用系统自带能力，不需要虚拟声卡。

<h2 id="features"><img src="./assets/readme/badges/features.svg" height="40" alt="核心功能"></h2>

- **录制与实时字幕**：系统声音、麦克风或混合录音；录音中可随时切换来源、修改项目名称而不中断；支持暂停、继续和实时字幕。
- **实时纪要与伴随浮窗**：录音中自动提炼结构化纪要，支持「课堂（逻辑树，可选极简辅助或详细推演）」与「会议（议题结论与待办清单）」双模式；可拆出为独立置顶悬浮窗，贴边吸附或收成拉手条，录完后可在文稿中回看定位。
- **本地转写**：macOS 使用 MLX Whisper，Windows 使用 faster-whisper / CTranslate2；支持录音精修和音视频导入；转写语言可选简体中文、繁体中文、英语或自动识别。
- **云端处理（可选）**：可选择上传音频转写，或只发送本地转写出的文字进行润色和摘要。上传前会再次确认。
- **文稿整理**：逐句时间戳与回放、说话人标记、AI 摘要与章节目录、录音中与录音后的时间线笔记（macOS 录音中与看稿时均可用 iPhone 直接拍照插入）、热词模板、搜索面板与替换、快捷键。
- **个性化**：浅色、深色和跟随系统外观；支持预设及自定义主题色、阅读字号与行距、摘要背景（白色 / 杂志灰），并可按需单独开关课件悬浮预览、复习与配乐等辅助功能。
- **导出与分享**：导出 Markdown 和音频；文稿可单份或多选打包成完整笔记包（zip），连同录音、时间线笔记、图片、摘要目录和课后笔记一起发给别人，对方用「导入笔记」即可原样恢复。
- **复习与配乐**：把章节、笔记和划线摘录加入「复习打卡」，按记住的程度自动排下一次复习；「总复习」把所有课件的复习集中到一处，还能按课件搜索回看知识；看稿时可以放自己的音乐作配乐。
- **长文稿流畅**：9 小时以上的逐字稿也能顺畅打开、滚动和按目录跳转，见 [v3.1.8 更新](https://github.com/Ayin-git1/tingdao/releases/tag/v3.1.8)。
- **项目管理**：历史项目支持搜索、排序、分组、归档、批量删除与在文件管理器中打开。删除内容先移入系统回收站。

<h2 id="privacy"><img src="./assets/readme/badges/privacy.svg" height="40" alt="隐私与数据"></h2>

- 默认本地运行，无账号或遥测；本地模式下录音和模型处理不离开电脑。
- 启动后默认向 GitHub Release 查询是否有新版本，只读取公开发布信息、不上传任何数据；可在「设置 → 关于」关闭自动检查。
- 只有在云端模式确认上传后，音频才会发送给所配置的第三方服务。选择“本地转写 + 云端后制作”时，只发送文稿文字。
- 项目与设置以普通文件保存在用户数据目录，可自行备份或删除。云端 API Key 在本机配置中加密保存；这不构成抵御本机用户或恶意程序的安全边界。

<h2 id="first-use"><img src="./assets/readme/badges/first-use.svg" height="40" alt="首次使用"></h2>

1. 首次打开（含老用户升级到 3.1.8 后）需先设置一个用户名：1–24 个英文字母，中文名可用拼音，用于分享笔记包时署名，之后可在「设置 → 外观与阅读」修改。
2. macOS 首次录音时，在系统提示中允许「屏幕录制」和麦克风权限；听道通过系统接口采集音频，不录制屏幕画面。
3. Windows 按下方步骤准备 Python 环境；安装版已包含 FFmpeg。
4. 在「设置 → 模型与服务 → 本地模型目录」中填写模型路径；需要云端服务时，在同页「云端」中配置并测试连接，再到「设置 → 录音与转写 → 对话模式」选择「云端」。
5. 在「设置 → 录音与转写」选择录音来源和麦克风输入源。系统声音采集跟随系统默认输出设备。

<h2 id="guide"><img src="./assets/readme/badges/guide.svg" height="40" alt="使用说明"></h2>

第一次打开听道（或从旧版升级到 3.1.7 及以后）时，项目栏里会有一份「听道使用说明」。它本身就是一份带录音的文稿，下面这些操作都能在里面直接试，看完归档或删掉即可。Windows 上把 ⌘ 换成 Ctrl，⌥ 换成 Alt。

**录音时**

- ⌘⇧R 开始录音，点计时条右边的小方块结束。录到一半可以换录音来源或直接重命名，录音不会断。
- 点录音工具条右侧的星标展开「实时纪要」，随时切换「课堂 / 会议」模式；点面板右上角按钮可拆成独立悬浮窗，支持置顶、贴边吸附与收成侧边拉手条，拖回主窗边缘即自动合回。
- ⌘N 记一句笔记，回车保存，时间点算在按回车的那一刻。
- ⌘F 搜索这次录音已经出现的文字，点结果回看前文，再点「回到实时」继续跟随。
- 图片可以直接拖进窗口，或按 ⌘V 粘贴；macOS 上按 ⌘⇧P 用 iPhone 拍照。图片都挂在当下的时间点上。

**看稿时**

- 点任意一段，从那里开始播放；空格暂停，↑ ↓ 跳句，按住 → 临时两倍速，松手恢复。
- 双击一段就地改字。改字、改格式、挪动或缩放图片后，按 ⌘Z 撤销、⌘⇧Z 重做。
- 选中文字会浮出工具栏：加粗、下划线、文字颜色、背景色，或把这句引用到笔记里。选中后 ⌘B、⌘U 也能直接用。
- 鼠标移到文稿右边那列细刻度上，会展开章节目录。

**文稿里的图片**

<p align="center"><img src="./assets/demo/note-images/drop-zones.png" width="680" alt="图片拖到某一段上时：落在上沿或下沿单独占一行，落在左侧或右侧靠边并让文字绕排"></p>

- 把图片拖到某一段上，松手的位置决定排法：上沿或下沿单独占一行，左侧或右侧靠边、文字绕着排。放好的图还能再拖，拖右下角手柄缩放，双击用系统看图软件打开。
- 在一段上右键「添加时间线笔记」，卡片里可以写字、放图。写的时候右键图片，有嵌入型、四周型环绕等五种排法。

**分享笔记**

- 在项目上右键「导出分享」，或点文稿工具栏的导出按钮；多选项目后也能批量导出。生成的是一个 zip 笔记包，打包时左下角会显示已处理多少 MB。
- 收到别人的笔记包，点侧栏「导入音频 / 视频」下方的「导入笔记」，直接选 zip（无需解压）或解压后的文件夹。录音、图片和笔记排版都会恢复；同名笔记自动加「（1）」，不会覆盖你已有的内容。

**复习与配乐**

- 文稿左侧边缘有「复习打卡」书签：点开后选「＋ 选章节」或「＋ 选笔记」（包括划线和背景色摘录）加入复习，第二天开始出现。复习时先回想，想不起来按空格「撕开胶带」看答案，再按 1–4 评分，听道据此安排下一次。
- 窗口左上角搜索按钮旁的「总复习」汇总所有课件：「总览」看今天的进度和本周记录，「今日复习」一次做完各课到期的内容，「知识回顾」按课件和类型筛选、搜索已加入的章节与笔记。
- 同一位置的「配乐」书签可以添加本机音乐、调音量、切换循环或随机；勾选「随文稿播放」后，配乐跟着文稿录音一起播放和暂停。

**容易漏掉的**

- 摘要生成后，生成按钮会收起来。鼠标在「AI 摘要」那一行停一两秒，右边才会出现重新生成。
- 项目栏收起后，把鼠标移到左上角的开关按钮上，项目栏会临时浮出来。
- 按住 ⌥ 再点复制，可以临时换成带时间戳的 Markdown 或剧本格式；⌘E 直接复制纯文本。
- 超过 2 小时的文稿打开时会先显示「正在加载文稿…」，正文排好后自动出现，期间可以继续操作别的项目。
- 项目栏或归档列表多选时，支持 `Shift + 点击` 区间连选、⌘A 全选当前列表、Esc 退出多选。
- 在「设置 → 外观与阅读 → 辅助功能」里，可以按需关闭课件悬浮预览、复习或配乐功能，并切换课堂纪要的「辅助 / 详细」风格。
- 记不住快捷键就按 ⌘/。

<h2 id="models"><img src="./assets/readme/badges/models.svg" height="40" alt="推荐模型组合"></h2>

作者日常使用的云端组合，全部来自阿里云百炼（DashScope），供参考。在「设置 → 模型与服务」中服务商选「Qwen百炼」，接口地址填 `https://dashscope.aliyuncs.com/api/v1` 并填入百炼 API Key；对话模式选「云端转写+后制作」。

| 用途 | 设置项 | 模型名 | 深度思考 |
|---|---|---|---|
| 音频转写 | 转写模型名 | `paraformer-v2` | — |
| 文稿精修 | 文稿精修 | `qwen-long` | 关 |
| 摘要与章节目录 | 摘要目录生成模型 | `qwen3.8-flash` | 关 |
| 笔记 | 笔记模型 | `deepseek-v4.1-flash` | 开 |

**摘要目录为什么推荐 `qwen3.8-flash`**：在作者实际使用中，它对全文的理解比 DeepSeek 更清晰，长逐字稿里哪里是新章节、哪里只是例子或补充，判断得明显更准；逻辑梳理和给内容打标签（H1 章节、H2 要点、H3 细节）的能力很突出，目录层级更干净，章节标题也能抓住每段主要讲的内容。关闭深度思考即可获得很好的效果，速度更快、更省 token。

模型名需与百炼控制台中的名称完全一致；费用按百炼计费规则由服务商收取。若不想上传音频，可改用「本地转写+云端后制作」，只把文稿文字发给精修、摘要和笔记模型。

<h2 id="dependencies"><img src="./assets/readme/badges/dependencies.svg" height="40" alt="运行依赖"></h2>

- **系统**：macOS 安装包支持 Apple Silicon 和 macOS 12.3+；Windows 支持 10/11 x64。
- **Python**：建议 3.10。Windows 安装版会自动索引已安装且具备听道依赖的 Python 虚拟环境；也可在设置中手动选择解释器，或通过 `TINGDAO_PY` 指定。
- **FFmpeg**：Windows 安装版已包含；macOS 和源码 zip 需要单独安装并加入 `PATH`，用于音视频导入、M4A 编码和音频预处理。macOS 录制中的输出音量直接通过系统 CoreAudio 调节；可选安装 `switchaudio-osx`，便于准确识别当前输出设备。
- **模型**：SenseVoiceSmall、Silero VAD 和 Whisper 模型均需自行下载，在设置中填写路径。macOS 的 MLX 模型不能用于 Windows；Windows 需使用 CTranslate2 格式。
- 系统声音采集：macOS 使用 ScreenCaptureKit，Windows 使用 WASAPI loopback，均无需虚拟声卡或额外驱动。

<h2 id="windows-setup"><img src="./assets/readme/badges/windows-setup.svg" height="40" alt="Windows 安装步骤"></h2>

适用于 Windows 10/11 x64 安装版。先从 [Releases](https://github.com/Ayin-git1/tingdao/releases) 下载并安装听道，然后在 PowerShell 中准备 Python 环境：

```powershell
winget install --id Python.Python.3.10 --exact
py -3.10 -m venv "$env:USERPROFILE\tingdao-venv"
$python = "$env:USERPROFILE\tingdao-venv\Scripts\python.exe"
& $python -m pip install --upgrade pip
& $python -m pip install numpy requests sherpa-onnx pyaudiowpatch faster-whisper
```

Windows 安装版已包含 FFmpeg。安装 Python 后重开 PowerShell，并确认 `py -3.10 --version` 可用。下载 SenseVoiceSmall、Silero VAD 和 CTranslate2 格式 Whisper 模型，在「设置 → 模型与服务 → 本地模型目录」填写路径。首次录音时允许麦克风访问。安装器在系统缺少 WebView2 时会联网下载运行时；源码 zip 运行还需自行安装 FFmpeg。

源码 zip 备用启动方式：在源码目录创建环境并安装 `requirements.txt`，再运行 `python app.py`。日常使用安装版无需下载源码。

<h2 id="workflow"><img src="./assets/readme/badges/workflow.svg" height="40" alt="工作方式"></h2>

1. 采集系统声音和/或麦克风，生成实时字幕与本地录音母带。
2. 按所选模式进行本地 Whisper 精修，或在用户确认后使用云端转写与后制作。
3. 精修完成后可单独生成 AI 摘要与章节目录；目录会落到真实时间戳，用于文稿标题和右侧导航。
4. 将逐句文稿、时间戳、笔记、摘要目录和音频保存在本地项目中，按需导出。

内部服务仅监听 `127.0.0.1`；数据默认保存在系统「文档」目录下的 `transcripts/`（macOS 为 `~/Documents/transcripts/`，Windows 跟随「文档」文件夹的实际位置），两个平台都可通过环境变量 `TINGDAO_DATA` 改到其他目录。

<h2 id="data"><img src="./assets/readme/badges/data.svg" height="40" alt="文件与数据"></h2>

源码 zip 包含 `app.py`（后端）、`thought_chain.py`（实时纪要）、`review_index.py`（总复习索引）、`index.html`（主界面）、`companion.html`（实时纪要伴随浮窗）、`whisper_worker.py` / `whisper_worker_windows.py`（本地精修）、`tingdao-mix.swift`（macOS 采集助手源码）、`opencc/`（随包附带的中文简繁转换库）、`requirements.txt` 和 `tauri-shell/` 原生窗口壳。打包时程序本体会先复制到 `tauri-shell/program/`（macOS）或由 `npm run stage:windows` 复制到 `tauri-shell/program-windows/`（Windows），这两个目录是生成产物，不入库。项目录音、文稿、设置、热词和日志保存在用户数据目录，处理缓存在其中的 `.cache/`，均不写入应用安装目录。

<h2 id="limitations"><img src="./assets/readme/badges/limitations.svg" height="40" alt="已知限制"></h2>

- Windows 录制中切换系统默认扬声器或耳机后，需要停止并重新开始录制。
- 录制中调整输出音量仅支持 macOS。
- SenseVoice 不支持热词；热词仅用于支持它的精修和云端转写模型。
- 同步云端转写需要返回逐句时间戳；异步文件服务通常会先将音频上传到服务商的临时存储。
- Windows 安装版仍需自行安装 Python 依赖并下载模型。

<h2 id="license"><img src="./assets/readme/badges/license.svg" height="40" alt="许可"></h2>

源码采用 [PolyForm Noncommercial License 1.0.0](./LICENSE)，仅限个人非商业使用；应表述为“源码公开”，不属于允许商业使用的 OSI 开源许可。第三方库、工具和模型各自遵循其上游许可，详见 [`THIRD-PARTY-NOTICES.md`](./THIRD-PARTY-NOTICES.md)。macOS 提供 DMG，Windows 提供 NSIS 安装包，源码 zip 作为备用方式。

<h2 id="updates"><img src="./assets/readme/badges/updates.svg" height="40" alt="v3.2.0 更新"></h2>

### v3.2.0 · 2026-12-14

[下载 macOS Apple Silicon 安装包](https://github.com/Ayin-git1/tingdao/releases/download/v3.2.0/tingdao_3.2.0_aarch64.dmg)。本版本暂无 Windows 安装包，Windows 用户请继续使用 [v3.1.10.4](https://github.com/Ayin-git1/tingdao/releases/download/v3.1.10.4/tingdao_3.1.10.4_x64-setup.exe)。

**你会获得的新功能**

- **录音中实时纪要（课堂 / 会议双模式）**：录音或暂停时，点击顶部工具条右侧的星标即可在主窗右侧平滑展开实时纪要，边听边自动把内容提炼成结构化要点卡片，走神回来扫一眼就能立刻接上。
  - **课堂模式**：按课程脉络自动生长最多三层逻辑树，并在「设置 → 外观与阅读」提供**辅助**（极简路标，低打扰）与**详细**（深度推演笔记）两种风格随时切换。
  - **会议模式**：过滤寒暄与冗余背景，横向提炼议题结论、关键权衡与带执行人/截止时间的待办清单；同一议题讨论改口或推翻结论时自动更新原卡片。
  - **静音自动休眠与实时热词纠偏**：较长停顿或静音时自动进入「休息中」节省额度；结合热词与上下文自动修正同音误识（不改动原始逐字稿），点击纠偏词可查看原词、手动修改、一键还原或反补到热词库。
  - **录完即查、笔记包随带**：录音结束后，文稿左侧边缘新增纪要书签，点开即可按全部或星标筛选并直达对应文稿段落；导出分享笔记包时也会一并打包并原样恢复。
- **独立伴随悬浮窗**：点击实时纪要右上角的拆出按钮，可将纪要变成独立悬浮窗，支持置顶、贴近屏幕或主窗边缘自动吸附、贴边收成微型拉手条，拖回主窗边缘松手即自动合回主窗——边看网课或开会都不遮挡主画面。
- **实时纪要专用模型配置**：「设置 → 模型与服务」新增「实时思维链」专用模型设置项，默认关闭深度思考以保证出卡速度；留空时自动沿用摘要或后制作模型。
- **外观与阅读新增「辅助功能」开关**：可在「设置 → 外观与阅读」中按个人习惯分别开关**课件悬浮预览**、**复习功能**和**配乐功能**。关闭后自动隐藏对应入口与侧边书签并重新补位，界面更专注清爽。
- **侧栏与归档多选快捷键**：批量管理项目时支持 `Shift + 点击` 区间连选、⌘A（Windows 为 Ctrl+A）全选当前列表、Esc 退出多选，批量导出、归档和删除更高效。

**你会获得的新优化**

- **AI 摘要目录层级更准确**：生成章节目录后会自动静默做一次全局层级复核，减少 H1 / H2 / H3 偏高、偏低或并列项误挂到下一级的情况，长文稿目录结构更清晰。
- **录音与处理中改名不中断**：录音、暂停或后台精修、云端转写过程中都可以直接重命名项目，不会打断当前录音，也不会影响正在进行的任务保存。
- **停止录音即时弹出云端确认**：点击停止录音后立即弹出「上传录音并转写？」确认框，不再等待实时纪要收尾完成才响应。
- **专注录音窗口自动收窄**：开始录音时主窗口自动平滑收窄为更省空间的专注尺寸，结束录音后自动恢复原窗口大小。
- **防误触弹窗保护**：设置面板、删除确认、云端上传确认等关键弹窗取消点击空白遮罩直接退出，避免误点打断操作或丢掉配置；下拉选择、排序与复制格式等轻量菜单仍可点击空白处随时收起。
- **长文稿更轻快，界面手感更统一**：长文稿渲染缓存改为后台空闲分片完成，打开和切换文稿更顺滑；侧栏开合与浮现过渡更利落；全界面升级为贴合系统窗口的嵌套同心圆角，配乐播放列表滚动条不再遮挡排序拖动手柄。

更早版本的更新说明见 [下载页面](https://github.com/Ayin-git1/tingdao/releases)，每个版本的页面顶部都有对应安装包的直接下载链接。
