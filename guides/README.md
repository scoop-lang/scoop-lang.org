---
title: 用户指南
nav_title: 目录
description: 安装 Scoop，编写第一个程序，添加项目依赖，发布和维护自己的库。
permalink: /index.html
order: 0
---

# 用户指南

第一次使用 Scoop，可以先按[快速开始](../docs/install.html)安装工具链。下面的指南从一个源文件开始，逐步介绍项目、依赖和发布。Windows 上的主命令是 `sco`。

## 编写程序

- 跟着[语言基础]({{ '/language-basics.html' | relative_url }})写一个文本统计程序，练习变量、函数、分支与循环。
- 在[语言导览](../docs/tour.html)里查询列车状态，给枚举加一个变体，观察编译器如何检查分支。
- 熟悉 Kotlin 的读者可以先看[语法差异](../docs/kotlin.html)，也可以系统阅读[《Scoop 程序设计》](https://book.scoop-lang.org/programming/)。

## 使用和发布库

- 把第一个程序[编译成 WebAssembly](../docs/install.html#wasm)，在 Node.js 中运行。
- [创建带测试的项目](../docs/install.html#project)，再[添加 JSON 库和生成器](../docs/install.html#manifest)。
- 根据任务选择[常用库](../reference/stdlib.html)，用 `scoop pm search` 和 `scoop pm info` 查阅[官方 registry](https://registry.scoop-lang.org/index.html) 中的版本和目标平台。
- 按照[发布指南]({{ '/registry.html' | relative_url }})打包一个库，建立本地 registry，再从另一个项目下载并运行它。

## 查阅资料

[语言参考](../reference/index.html)说明每条语法规则的含义。[系统库 API 文档](../api/index.html)列出类型、函数和用法。完整教程收录在 [Scoop 图书](https://book.scoop-lang.org/)，界面开发见[《Scoop UI 编程指南》](https://book.scoop-lang.org/ui/)。
