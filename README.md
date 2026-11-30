# HKcard-master

中文金融科普视频制作技能：资料核查、口语化脚本、实际配音同步 HTML 动画、双比例封面及 1080P MP4。

## 安装

下载本仓库 ZIP，解压后将 `skills/hkcard-master` 整个文件夹放到你的 agent 技能目录。Codex 项目级可放在 `.agents/skills/hkcard-master`。重新开启会话后使用 `$hkcard-master` 并提供选题。

## 使用

先选择视频风格、交付口播稿，定稿后用豆包自动配音或导入用户提供的音频。技能据实际配音制作 7–10 个分镜、字幕、预览和视频。封面用 imagegen 生成；网页托管可使用 Sites。需要相关工具和权限，安装技能不会自动安装或授权这些服务。

本包带有 Canvas 模板及固定片尾。导出需要 Node.js、Playwright、Python 和 FFmpeg，依实际工作流配置。随附示例不是开箱即用的视频成品。

正片支持 1:1（1080 × 1080）、16:9（1920 × 1080）及 3:4（1080 × 1440）。发布用封面分别为 16:9 与 3:4。

## 豆包自动配音

将 [示例配置](skills/hkcard-master/references/doubao-config.example.json) 保存为用户主目录下的 ~/.codex/hkcard-doubao.local.json，并设置本机环境变量 DOUBAO_API_KEY。也可以在本机配置中添加 key_file，指向只存放 API Key 的文本文件。蓝金风格需要在 styles 中添加 blue-gold 及自己获授权的 speaker 和 resource_id。定稿后按 [配音说明](skills/hkcard-master/references/narration.md) 执行。

## 个人配置

深蓝金色风默认口播人设为米亚，含“十年香港理财经历”的自我介绍，人物仅用于独立封面。其他使用者须替换成自己的真实介绍及授权头像；本包未包含米亚头像。固定片尾的资料领取引导也应按自己的实际渠道调整。旧作品只作风格参考，金融事实须重新核查。

说明与代码采用 MIT 许可。参考图片、人物肖像及第三方标识不在代码许可授权范围内，发布时请使用自己有权使用的素材。
