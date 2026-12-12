<div align="center">

# 知习 LearnDesk

**把视频、讲义、笔记和练习放在同一节课里**

Windows 桌面 · 本地优先 · 多科目编排 · 时间点笔记 · 题库与复习

[![CI](https://github.com/whywuhaoyu/LearnDesk/actions/workflows/ci.yml/badge.svg)](https://github.com/whywuhaoyu/LearnDesk/actions/workflows/ci.yml)
[![预览版本](https://img.shields.io/badge/version-v0.1.0-5d6b57?style=flat-square&labelColor=252a25)](docs/releases/v0.1.0.md)
[![平台](https://img.shields.io/badge/platform-Windows%20x64-396794?style=flat-square&labelColor=252a25)](BUILD.md)
[![下载](https://img.shields.io/github/downloads/whywuhaoyu/LearnDesk/total?label=downloads&style=flat-square&labelColor=252a25&color=6c5b7b)](https://github.com/whywuhaoyu/LearnDesk/releases)
[![许可](https://img.shields.io/badge/license-MIT-815f36?style=flat-square&labelColor=252a25)](LICENSE)

[下载与安装](#下载与安装) · [视频课堂](#一边看课一边对照讲义) · [自建课程](#建立自己的课程) · [练习与复习](#从错题回到原课) · [使用说明](docs/使用说明.md) · [更新记录](CHANGELOG.md) · [反馈问题](https://github.com/whywuhaoyu/LearnDesk/issues)

<br />

<img src="docs/assets/hero-showcase.png" alt="知习今日学习，继续观看人工智能基础，右侧可直达讲义和 Java 技术实战" width="100%" />

</div>

---

## 从上次停下的地方继续

昨天看到 00:42，今天只记得老师讲了一个迟到的例子。打开知习，点「继续学习」，视频回到原来的位置。点笔记上的时间，就能同时找到当时看的那一页。

**想先走一遍完整流程，选「添加 AI 入门和 Java 实践示例」。** 打开「人工智能基础」第 2 节，试试看能不能从“我迟到了”推断出“公交晚点”。短片、24 页讲义和随堂题都在本机，关掉网络也能学。

全新安装从空库开始。下图的课程进度、笔记和作答使用演示数据。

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

1. 在 [GitHub Releases](https://github.com/whywuhaoyu/LearnDesk/releases) 选择标有 **Pre-release** 的 v0.1.0，下载 `LearnDesk-v0.1.0-windows-x64.zip` 和同版本的 `SHA256SUMS.txt` 校验文件。
2. 在 PowerShell 中执行下方命令，与校验文件中 ZIP 对应行的 SHA-256 比对。
3. 把压缩包完整解压到新目录，保留 `backend` 和 `third-party`。启动 `LearnDesk.exe`，程序会自动启动本机服务。

```powershell
Get-FileHash .\LearnDesk-v0.1.0-windows-x64.zip -Algorithm SHA256
```

需要 Windows x64 和 Microsoft Edge WebView2 Runtime。发布包无需另装 Python、Node.js 或 Rust。预览版没有代码签名，第一次使用建议先试用示例，升级前请备份自己的数据。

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
