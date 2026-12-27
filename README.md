<div align="center">

<img src="desktop/loading/icon.svg" width="68" alt="" />

# 知习 LearnDesk

**沿着课程学下去，也能从每天的一个新问题出发**

Windows 桌面 · 本地优先 · 系统课程 · 时间点笔记 · 每日阅读 · 练习与回顾

[![CI](https://github.com/whywuhaoyu/LearnDesk/actions/workflows/ci.yml/badge.svg)](https://github.com/whywuhaoyu/LearnDesk/actions/workflows/ci.yml)
[![当前版本](https://img.shields.io/badge/version-v0.2.0-5d6b57?style=flat-square&labelColor=252a25)](docs/releases/v0.2.0.md)
[![平台](https://img.shields.io/badge/platform-Windows%20x64-396794?style=flat-square&labelColor=252a25)](BUILD.md)
[![下载](https://img.shields.io/github/downloads/whywuhaoyu/LearnDesk/total?label=downloads&style=flat-square&labelColor=252a25&color=6c5b7b)](https://github.com/whywuhaoyu/LearnDesk/releases)
[![许可](https://img.shields.io/badge/license-MIT-815f36?style=flat-square&labelColor=252a25)](LICENSE)

[下载与安装](#下载与安装) · [视频课堂](#一边看课一边对照讲义) · [自建课程](#建立自己的课程) · [练习与复习](#从错题回到原课) · [使用说明](docs/使用说明.md) · [更新记录](CHANGELOG.md) · [反馈问题](https://github.com/whywuhaoyu/LearnDesk/issues)

<br />

<img src="docs/assets/hero-showcase.png" alt="知习今日学习，继续观看人工智能基础，右侧可直达讲义和 Java 技术实战" width="100%" />

<sub>截图和动图展示 v0.1.0 的示例课程。新版导航、问题探索和学习回顾见 <a href="docs/个人问题与学习回顾.md">v0.2.0 操作指南</a>。</sub>

</div>

---

## 从上次停下的地方继续

昨天看到 00:42，今天只记得老师讲了一个迟到的例子。打开知习，点「继续学习」，视频回到原来的位置。点笔记上的时间，就能同时找到当时看的那一页。

**想先走一遍完整流程，选「添加 AI 入门和 Java 实践示例」。** 打开「人工智能基础」第 2 节，试试看能不能从“我迟到了”推断出“公交晚点”。短片、24 页讲义和随堂题都在本机，关掉网络也能学。

全新安装从空库开始。下图的课程进度、笔记和作答使用演示数据。

## 每天留几分钟给新问题

「今天」提供 5、10、20、30、60 分钟和「不限」。按剩余阅读时间、实际小节和复习记录挑一件事，随时可以直接继续课程。课外阅读和课堂进度各自保留。

在「每日阅读」连接已有的 `00-每日阅读.md`。可以先做预测，也可以直接读。沿目录、摘录和文中说明回到原段落。题解就绪后再做三道检验题。到「学习回顾 → 认知档案」区分独立首答、用过提示的复答和自己记下的疑问。写作任务需要另外配置，阅读无需启动模型。

遇到没想明白的地方，用 Ctrl + Shift + Q 记下问题。以后读到相关内容，可以核对原段、加入证据、比较前后两次判断，再用自己的话保存解释。按 Ctrl + K 可以检索问题、文章和资料。每周从「学习回顾」选出想保留的内容，预览后再导出。

参阅[五分钟体验与十个常用入口](docs/个人问题与学习回顾.md)、[使用说明](docs/使用说明.md)和[每日阅读与隐私](docs/数据与隐私.md#每日阅读与写作任务)。

## 一边看课，一边对照讲义

![继续上次的课程，翻到第 19 页，保存个人书签和时间点笔记](docs/assets/classroom-video.gif)

- **看视频**　工具栏可以收起。宽屏可拖动讲义分栏，窄屏切换视频、资料、笔记和练习。
- **对照原文**　教师建议读第 18 页，你可以把第 19 页记为书签。两个入口互相独立。
- **保存疑问**　选中可复制的原文，写下自己的解释，按 `Ctrl + Enter` 保存。稍后点击笔记上的时间和页码回到原处。
- **切换来源**　主视频和备用视频分开记录。本机播放器能读取进度，受原站限制时可手动记时间。

[查看课堂原图](docs/assets/classroom.png) · [查看课程目录](docs/assets/course-library.png)

## 建立自己的课程

把一个单元拆成几个当天能完成的小节。给小节加一段视频、一份资料或一道现有题目。调换顺序后，笔记仍跟着原来的小节。

![新建英语阅读课，从题库选题，调整小节顺序，预览并保存](docs/assets/course-builder.gif)

| 想做的事 | 从这里开始 |
| --- | --- |
| 学一门新科目 | [新建科目和课程编排](docs/课程编排.md) |
| 导入一套整理好的课 | [课程包格式、资源清单与版本更新](docs/课程包格式.md) |
| 把已有练习放进课堂 | [题库导入和候选题校对](docs/题库导入.md) |

## 从错题回到原课

![展开随堂简答题，作答后对照参考答案，选择掌握程度再回到视频](docs/assets/lesson-practice.gif)

提交回答后再对照参考答案。主观题由你自评。点「加入复习」保留这道题，回看时可以返回相应的小节。看完视频、答对问题和交付实验是三项不同的记录。

| 自由练习 | 错题复习 |
| --- | --- |
| [![选择题与右侧答题卡](docs/assets/practice.png)](docs/assets/practice.png) | [![核对回答并自评](docs/assets/review.png)](docs/assets/review.png) |
| 选择题库和范围，随时接着写草稿 | 先回忆再看答案，留下下一轮需要巩固的内容 |

随堂作答、自由练习、复习和[计时考试](docs/assets/exam.png)分开保存。还可用背诵教师练习口头表达，语音能力需另配本地模型。新库不预置特定考试的题目。

## 把知识用起来

Java 技术实战共 4 个单元、16 节课。先处理一个模拟接口的参数校验，再练事务、服务调用与日志排查，最后检查模型给出的判断有没有证据。可以在自己的 IDE 写代码，把执行结果和复盘放回实验记录里。

![Java 实验，从响应找出缺少的参数，核对答案并记录处理过程](docs/assets/java-lab.png)

## 按需辅导与本地保存

需要一点提示时先读课内提示。主动提问时可以把选段和问题发给已配置的 DeepTutor。得到的建议可以放进草稿，保存由你决定。外部课程网站、评阅工具和模型分别使用各自的设置。

在「设置 → 数据与备份」创建[完整备份](docs/assets/backup.png)。托管文件随备份保存，外部引用原件需要单独保管。升级、换机或导入旧记录前，先看[迁移与恢复](docs/迁移与恢复.md)和[数据与隐私](docs/数据与隐私.md)。

## 下载与安装

1. 到 [v0.2.0 发布页](https://github.com/whywuhaoyu/LearnDesk/releases/tag/v0.2.0) 下载 `LearnDesk-v0.2.0-windows-x64.zip` 和 `LearnDesk-v0.2.0-SHA256SUMS.txt`。升级前先创建完整备份，保留原程序和数据目录配置。
2. 在 PowerShell 中执行下方命令，与校验文件中 ZIP 对应行的 SHA-256 比对。
3. 把压缩包完整解压到新目录，保留 `backend` 和 `third-party`。启动 `LearnDesk.exe`，程序会自动启动本机服务。

```powershell
Get-FileHash .\LearnDesk-v0.2.0-windows-x64.zip -Algorithm SHA256
```

需要 Windows x64 和 Microsoft Edge WebView2 Runtime。便携包无需另装 Python、Node.js 或 Rust。本版没有 Windows 代码签名。若旧版使用了 `learndesk.env`，请先核对并沿用原配置，完整步骤见[版本说明](docs/releases/v0.2.0.md)。

用不上示例课时，可直接新建科目或导入 `.learncourse` 文件。示例中的演示短片没有配音。外部课程视频、整套个人学习路线和本地模型不随程序分发。

## 从源码构建

使用 PowerShell 7、Python 3.12 x64、Node.js 22 和 Rust MSVC 工具链。

```powershell
git clone https://github.com/whywuhaoyu/LearnDesk.git
Set-Location LearnDesk
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe scripts/course_pack.py --examples
pwsh -NoProfile -File scripts/build.ps1 -Python .\.venv\Scripts\python.exe
```

最后一行的 `PACKAGE=` 给出便携目录。[构建说明](BUILD.md) 还介绍如何生成演示数据、运行测试和复核发行包。

## 参与贡献

可通过 [Issues](https://github.com/whywuhaoyu/LearnDesk/issues) 提交问题和改进建议。提交代码前请阅读[贡献指南](CONTRIBUTING.md)和[架构说明](docs/架构说明.md)。涉及隐私或安全的问题请按[安全说明](SECURITY.md)处理。

## 开源许可

原创代码和随附的原创示例采用 [MIT](LICENSE)。项目保留来自 StudyDesk 的版权声明。依赖及素材各有授权，详见[第三方许可和来源](docs/third-party/README.md)。请勿把个人备份、授权内容或凭据提交到仓库。
