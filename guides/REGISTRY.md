---
title: 如何组织和发布 registry
nav_title: 组织和发布 registry
description: 用 scoop pm 打包源码和目标归档，维护静态 registry，并在另一个项目中验证下载和构建。
permalink: /registry.html
order: 20
---

# 如何组织和发布 registry

项目添加依赖时，包管理器会从 registry 选择版本、下载所需归档并缓存。只想使用已发布的库，可以先看[给项目添加依赖](../docs/install.html#manifest)或浏览[官方 registry](https://registry.scoop-lang.org/index.html)。

本文面向库作者和 registry 维护者。先用 `scoop pm` 生成静态文件，再通过 HTTP(S) 提供给使用者。具体协议见[包管理规范](https://github.com/scoop-lang/scoop/blob/main/docs/specs/SCOOP-PACKAGE-SPEC.md#8-源码-registry)。

## 1. 打包与索引命令

| 命令 | 用途 |
| --- | --- |
| `scoop pm package --list` | 预览转换后的清单和归档文件列表 |
| `scoop pm package --check` | 生成归档，解包后在独立目录构建，检查发布包是否包含所需输入 |
| `scoop pm registry init` | 初始化本地静态目录和格式配置 |
| `scoop pm registry add` | 添加源码包及配套的目标归档，更新包索引 |
| `scoop pm registry check` | 与已有的目录比较，验证新增版本和归档 |
| `scoop pm registry yank` / `unyank` | 撤回或恢复指定版本 |
| `scoop pm registry reindex` | 重建搜索目录，从源码归档补齐缺失的版本详情 |
| `scoop pm publish --registry local` | 在本机仓库发布版本，供其他本机项目试用 |

以上命令在本地操作。上传归档、发布索引和刷新缓存由站点的部署流程负责。可以用 `scoop pm registry --help` 查看命令列表。

## 2. 组织 registry

### 2.1 选择稳定的地址和目录

例如把 registry base 定为 `https://packages.example.org/scoop/`，站点对应目录为：

```text
site/
├── config.json
├── packages.json
├── metadata/
│   └── org.example/
│       └── answer/
│           ├── 1.0.0.json
│           └── 1.1.0.json
├── packages/
│   └── org.example/
│       ├── answer.json
│       └── json.json
└── archives/
    └── org.example/
        ├── answer/
        │   ├── 1.0.0.tar.zst
        │   └── 1.1.0.tar.zst
        └── json/
            └── 2.0.0.tar.zst
```

`config.json` 的完整内容为 `{"format":2}`。索引路径固定为 `packages/<group>/<name>.json`，group 和 name 中的点都不拆成目录；例如 `org.example:net.http` 对应 `packages/org.example/net.http.json`。归档路径由索引的 `archive` 字段决定，上面的 `archives/` 布局只是便于维护的约定。

group/name 使用小写 ASCII，每个点分段匹配 `[a-z][a-z0-9-]*`；版本使用完整 SemVer，例如 `1.2.3`，不能写 `v1.2.3`。分发单位是 Cone；源码中的 `package` 是 namespace，不决定 registry 路径。

base 必须是 HTTP(S) 目录 URL，不能带 query、fragment 或内嵌凭据，建议始终写出末尾 `/`。相对归档 URL 按 **registry base** 解析：`archives/org.example/answer/1.0.0.tar.zst` 在上述地址下指向 `/scoop/archives/…`，不相对 `packages/org.example/answer.json` 解析。以 `/` 开头会指向域名根路径；跨站点存放归档时写完整 HTTPS URL。

registry URL 参与来源选择和缓存定位。应在首次发布前确定长期使用的地址；重定向不会自动把两个不同的 base 当成同一来源。

### 2.2 维护仓库与对外站点

可以用一个独立 Git 仓库保存 `config.json`、包索引、发布说明和部署配置。少量归档可以一起管理；归档较多时，将它们放到对象存储，通过索引中的绝对 URL 引用，索引仍按普通文本变更维护。

库的开发仓库、registry 维护仓库和对外静态目录承担不同工作：库仓库保存源码与测试，registry 维护仓库记录版本变更，部署产物只包含客户端需要的文件及可选说明页面。workspace 的每个 Cone 各有自己的索引和归档，不把整个 workspace 当成一个包发布。

同一个包索引的写入需要串行进行。每次以当前索引为基础追加版本，避免两个任务分别写回而丢失另一方的版本。构建只需读取用到的包索引和归档。`scoop pm search` 和 `scoop pm info` 还会读取根目录的 `packages.json`，`info` 再读取 `metadata/<group>/<name>/<version>.json`。更新旧站点时，在本地运行 `scoop pm registry reindex --root site` 生成这些文件。

### 2.3 每个版本需要哪些信息

索引顶层是一个 JSON 对象，必需字段为 `format: 2`、`group`、`name`、`versions`。`versions` 是版本记录数组，可以为空；完整版本号不能重复，数组顺序不决定版本选择。格式 2 拒绝未知字段。

| 版本字段 | 内容 |
| --- | --- |
| `version` | 与归档清单相同的完整版本号 |
| `kind` | `library`、`executable` 或 `native-app`，只有库能作为普通依赖 |
| `dependencies` | 生产依赖数组，每项包含 `key`、`version`、`source` |
| `archive` | 相对 base 的归档路径，或完整 HTTP(S) URL |
| `sha256` | **压缩后的归档字节**的 SHA-256，64 位小写十六进制 |
| `yanked` | 布尔值；新发布为 `false` |

可选字段 `supported-targets` 列出支持的目标，`native-archives` 按目标名记录静态库归档路径与 SHA-256。包管理器根据当前目标选择兼容版本，并在构建需要时获取相应的归档。

依赖的 `source` 有三种格式。

| 来源 | 索引中的 `source` |
| --- | --- |
| Registry | `{"kind":"registry","registry":"https://packages.example.org/scoop/"}` |
| Git | `{"kind":"git","git":"仓库 URL","commit":"完整 commit ID","subdir":"包目录"}` |
| 默认查找 | `{"kind":"sysroot"}`，先查本地匹配产物，缺少时按默认 registry 解析 |

版本要求与 `Cone.toml` 相同，例如 `1.0.0` 表示兼容范围，`=1.0.0` 才表示精确版本。每个非 core 包的索引必须包含 `scoop:scoop.core` 的 `=0.1.0` 依赖；即使源码清单省略了这个隐式依赖，也要在索引中展开。普通包使用 sysroot 来源即可，不必把 core 上传到 registry。

索引只记录生产依赖，不记录测试依赖，也不复制依赖包的归档地址。客户端先根据这些 metadata 求解，再下载选中的版本。已发布清单的坐标、kind、有效生产依赖必须与索引一致。

## 3. 准备可独立消费的源码包

一个源码包的 tar 根目录应直接是：

```text
Cone.toml
src/answer.scoop
README.md
LICENSE
```

不要再包一层 `answer-1.0.0/`。归档类型为 **zstd 压缩的 tar**，包含普通文件和目录；当前 reader 不接受 symlink、hardlink 等条目。打包时应把需要的文件内容写成普通文件。

执行 `scoop pm package` 时，包管理器会展开工作区继承和默认 registry 地址，移除本地覆盖与发布配置，并把 Git 引用固定到具体提交。发布者的 `Cone.lock`、缓存和构建产物不会放进源码包。

打包前先检查以下输入。

1. 本地 `path` 依赖需要版本要求和可确定的默认 registry，才能转换成可发布的依赖。将只在本机存在的 `artifact` 改为可获取的源码依赖。
2. 用 `[publish]` 的 `include` 和 `exclude` 调整文件列表。包外资源可以通过 `[[publish.files]]` 映射进归档。
3. 检查各平台分支需要的源码、资源和原生头文件。随包分发的目标静态库独立归档，外部系统 SDK 仍由构建环境提供。
4. 通过 `--list` 核对发布清单，再用 `--check` 验证解包后的构建。要验证其他目标，可以额外指定 `--target <triple>`。

## 4. 从零跑通一个 registry

下面用 macOS / Linux shell 演示如何发布 `org.example:answer:1.0.0`，再从一个独立项目调用它。准备好 Scoop 工具链和 Python 3。

### 4.1 写一个独立库

在新目录执行，后续命令都以 `registry-demo` 为工作目录：

```sh
mkdir registry-demo
cd registry-demo
mkdir -p package/src consumer/src

cat > package/Cone.toml <<'TOML'
schema = 1

[cone]
group = "org.example"
name = "answer"
version = "1.0.0"
kind = "library"
TOML

cat > package/src/answer.scoop <<'SCOOP'
package org.example

public fun answer(): Int = 42
SCOOP
```

源码显式声明了与 group 匹配的 package。这里没有第三方依赖，隐式 core 由消费者的 sysroot 提供。

### 4.2 生成归档和索引

继续在 `registry-demo` 中执行以下命令。先初始化空目录 `baseline`，再将它复制到工作目录 `site`，这样可以比较发布前后的索引。

```sh
scoop pm package package --list
scoop pm package package --check
scoop pm registry init --root baseline
cp -R baseline site
scoop pm registry add --root site package/target/package/org.example/answer/1.0.0.tar.zst
scoop pm registry check --root site --against baseline
```

`site/config.json` 记录格式版本，`site/packages/org.example/answer.json` 列出依赖、归档位置与摘要，源码归档在 `site/archives/org.example/answer/` 下。维护已有站点时，使用当前发布目录作为基线，在副本中追加新版本。

### 4.3 用 HTTP 提供静态文件

另开一个终端，进入同一个 `registry-demo` 目录并保持以下进程运行：

```sh
python3 -m http.server 8765 --bind 127.0.0.1 --directory site
```

此时 base 是 `http://127.0.0.1:8765/`。在原终端用以下命令检查搜索和包详情。

```sh
scoop pm search answer --registry http://127.0.0.1:8765/
scoop pm info org.example:answer --registry http://127.0.0.1:8765/
```

消费项目还会请求 `/config.json`、`/packages/org.example/answer.json` 和索引指定的归档。自建 registry 使用 HTTP(S) 地址，本机的 `local` 仓库可以直接读写。这里的 [Python HTTP 服务](https://docs.python.org/3/library/http.server.html) 仅供本机演示。

### 4.4 由消费者下载并编译

回到原终端，创建独立消费者：

```sh
cat > consumer/Cone.toml <<'TOML'
schema = 1

[cone]
group = "dev.demo"
name = "app"
version = "0.1.0"
kind = "executable"

[dependencies]
"org.example:answer" = { version = "1.0.0", registry = "http://127.0.0.1:8765/" }
TOML

cat > consumer/src/main.scoop <<'SCOOP'
package dev.demo

import org.example.answer

fun main() {
    if (answer() != 42) throw IllegalStateException()
    println("registry ok")
}
SCOOP

export SCOOP_PACKAGE_CACHE_DIR="$PWD/package-cache"
scoop run consumer --release
scoop pm deps consumer --why org.example:answer
scoop run consumer --release --frozen
```

首次 `run` 自动解析、下载、生成 `consumer/Cone.lock` 并编译，程序输出 `registry ok`；不要求先手动 resolve。再次 frozen 运行使用同一锁定版本及本地输入，仍输出 `registry ok`。源码、工具和 HTTP 服务均保持原位；可从服务访问日志确认第二次运行没有下载请求。

示例使用独立包缓存，便于观察首次下载；日常不设置该环境变量时默认共享 `~/.scoop/packages/`。若本机代理把回环地址也转发出去，请在现有 `NO_PROXY`/`no_proxy` 中加入 `127.0.0.1`。

## 5. 发布新版本与撤回版本

### 5.1 发布顺序

每次发布一个新的完整版本，例如 `1.1.0`：

1. 在库仓库完成正常测试，在待发布目录生成独立清单与归档。依赖的新版本应先发布，使消费者能解出完整依赖图。
2. 从待发布归档创建一个临时静态目录和独立消费者，执行与上节相同的 resolve/build/run；有测试时另验收测试用途。保留原始源码和工具。一次宿主验证只说明该 target 可用，多平台声明仍需在相应目标验证。
3. 将最终归档上传到正式、稳定的 URL；校验上传后的字节与本地摘要一致。**计算摘要后不要重新压缩归档**。
4. 保留原索引的全部版本记录，追加新版本，确认正式 URL 已可读取，再原子替换对应包的 JSON。本地文件可先写同目录临时文件再 rename；远端使用托管服务的完整文件/对象发布方式。避免直接写入正在提供服务的 JSON 文件。
5. 如果使用 CDN，更新对应索引的缓存；再用面向正式 base 的独立消费者确认新版本可选、可下载、可构建。

归档与索引分开托管时，必须先发布归档，再发布索引。整站部署时，部署产物必须保留旧版本的索引条目及归档；单包更新不要求全 registry 事务。

每次发布前，用 `scoop pm registry check --root site --against baseline` 检查候选目录。还可以加上 `--build-target <triple>`，对声明支持该目标的新包执行构建。

### 5.2 版本不可变

已经发布的版本不能替换源码、修改依赖 metadata、更换 `archive` 或重写 `sha256`。修复代码、清单、资源遗漏和打包错误都应使用新版本。即使解压内容相同，重新压缩也可能产生不同摘要，不能覆盖旧 URL。

索引记录只有 `yanked` 状态可以改变。归档位置需要迁移时，应继续让旧 URL 返回原始字节，后续新版本再使用新的归档地址。整体更换 registry base 则是消费者的来源变更，应显式处理清单与 lock。

### 5.3 撤回与恢复

在本地副本中按需执行撤回或恢复命令，核对变化后重新部署索引。

```sh
# 撤回版本
scoop pm registry yank --root site org.example:answer:1.0.0
# 恢复版本
scoop pm registry unyank --root site org.example:answer:1.0.0
```

| 操作或消费者状态 | 结果 |
| --- | --- |
| 把 `yanked` 改为 `true` | 新的版本选择排除该版本 |
| 已有有效 `Cone.lock` 锁定该版本 | 仍可继续使用，locked fetch 仍可获取 |
| 新选择时使用 `update --precise` 指向撤回版本 | 不会绕过撤回限制 |
| 把 `yanked` 改回 `false` | 后续取得该索引的解析可以再次选择 |

不要删除被撤回版本的索引记录或归档：新机器执行旧 lock 的 fetch 时，仍可能需要索引中的完整依赖 metadata。撤回不主动替换已锁定选择，也不会让已有本地缓存失效。

## 6. 部署到正式站点

只要普通 GET 能返回原始 JSON 和归档字节，托管方式就满足读取协议。不需要 HEAD、Range、POST、目录浏览或服务端版本求解。缺失文件应返回 404，不能套用单页应用的规则回退到 `index.html`。

### 6.1 已有 HTTPS 站点或对象存储

最直接的方案是把 `site/` 内的 `config.json`、`packages/` 与 `archives/` 部署到现有 HTTPS 静态目录。以 Nginx 为例，文件放在 `/srv/www/scoop/`，在已有 HTTPS `server` 中增加：

```nginx
location /scoop/ {
    root /srv/www;
    try_files $uri =404;
}
```

这样 `/scoop/config.json` 对应 `/srv/www/scoop/config.json`。`root` 后面不再重复 `/scoop`；目录映射方式见 [Nginx 静态文件说明](https://nginx.org/en/docs/beginners_guide.html#static)。

对象存储也使用相同的文件 key 和读取地址，可以通过现有 HTTPS 域名/CDN 提供。将 `config.json` 和 `packages/` 下的 JSON 作为可更新文件，采用较短缓存或部署后刷新；不可变归档可以长期缓存。HTTP 缓存策略由站点设置，不是 Scoop 协议的新字段。

当前 registry 客户端没有登录命令、Bearer token 配置或专用认证头接口。受限 registry 应选择客户端所在网络可直接读取的 HTTP(S) 端点；Git 私有依赖则使用既有系统 Git 配置。上传仍用站点原有的部署工具。

### 6.2 小规模 GitHub Pages 托管

小规模公开 registry 可以将静态目录通过 Pages 发布：

1. 在 registry 仓库的 Pages 设置中选择 GitHub Actions 发布方式。
2. 按官方自定义工作流配置 `configure-pages`、`upload-pages-artifact` 和 `deploy-pages`，部署 `site/` 中的公开文件，排除本地的 `.scoop/` 工作目录。部署 job 的权限与 environment 使用官方模板。[自定义工作流说明](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)
3. 在部署内容顶层加一个简单的 `index.html` 作为站点入口；Scoop 客户端仍只读取 registry 文件。Pages 的入口要求见[建站说明](https://docs.github.com/en/pages/getting-started-with-github-pages/creating-a-github-pages-site)。
4. 将实际发布目录 URL 用作 base，例如 `https://example.github.io/scoop-registry/`，并检查其下的 `config.json` 和包索引可直接读取。依赖包的发布清单也必须使用正式来源 URL。

Pages 有站点容量、带宽及部署限制，选型时核对[官方限制](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)。大量归档可以放到适合文件分发的存储，仅在 Pages 保留索引；首次发布时就确定归档位置，避免以后改动已发布记录。

## 7. 消费者接入与更新

单个依赖可以像示例一样写显式 `registry`。同一个项目大部分依赖使用同一 registry 时，也可在开发清单中配置：

```toml
[registry]
default = "https://packages.example.org/scoop/"

[dependencies]
"org.example:answer" = "1.0.0"
```

没有显式指定来源时，先查找 `--cone-path` 和目标工具链中匹配的库。当前目标包提供 `scoop.core` 和 `scoop.test`。`scoop.std`、`scoop.platform` 等独立发布的库通常从默认 registry 获取。默认 registry 依次取自当前 Cone、工作区根和用户配置，均未配置时使用 `https://registry.scoop-lang.org/`。

```sh
scoop pm resolve consumer
scoop pm fetch consumer
scoop pm update consumer --package org.example:answer
scoop pm deps consumer --why org.example:answer
scoop build consumer --release --locked
```

resolve 可创建或更新 lock；fetch 要求已有适用的 lock，只准备锁定来源；update 才主动尝试新的兼容版本。针对一个确定版本可以追加 `--precise 1.1.0`，但该版本仍须满足清单和完整依赖图的要求。`--package` 在 update 中选择待更新的依赖，`-p` 选择 workspace 根成员。

建议将 `Cone.lock` 提交到消费者仓库。默认构建保留有效选择，不因站点发布新版本就自动更新；`--locked` 允许下载缺少的锁定源码，`--offline` 仅使用本地信息，`--frozen` 等于二者同时启用。初次离线使用前要为实际 target 和用途完成 fetch；生产与测试分别准备，测试可用 `scoop pm resolve consumer --purpose test`。

PM 与构建共用 `SCOOP_PACKAGE_CACHE_DIR` 环境变量。命令行覆盖的名字有区别：`scoop pm … --package-cache-dir <目录>`，而 `scoop build/run … --package-cache <目录>`。包源码缓存与编译缓存是两个目录；不要修改 PM 共享源码来开发修复，应使用本地 path 或根 overrides。

## 8. 常见问题

| 现象 | 检查内容 |
| --- | --- |
| `config.json` 或索引 404 | base 是否包含部署子路径；group 中的点是否被错误拆成目录 |
| JSON 解析失败或 unknown field | 返回的是不是 HTML 首页/登录页；字段是否严格符合格式 2 |
| `missing the exact implicit core edge` | 索引是否展开了 `scoop:scoop.core` 的 `=0.1.0` 生产依赖 |
| 找不到归档根目录的 `Cone.toml` | tar 是否额外包了一层目录 |
| `SHA-256 mismatch` | 摘要是否来自最终压缩字节；上传后内容是否被重新生成或替换 |
| `archive manifest does not match registry metadata` | 坐标、kind、依赖要求、来源 URL、Git commit/subdir 是否与清单一致 |
| 已发布清单仍要求 workspace/path/default 来源 | 是否展开了继承和普通依赖 URL，是否同时处理了测试依赖 |
| `immutable registry version metadata changed` | 是否修改了已发布版本；修复应发新版本，不能要求消费者清缓存来接受覆盖 |
| 新版本发布后普通 build 仍使用旧版本 | 有效 lock 优先；显式 update，并检查版本范围与索引缓存 |
| 单机可用，新机器 locked fetch 失败 | 旧版本的索引/归档是否还在，来源 URL 和系统库是否可用 |
| 离线缺少包或索引 | 先在线 fetch/resolve 对应 target 与用途，不把 offline 当作自动获取 |
| 更换 registry 后出现同包来源冲突 | 检查根与传递依赖中的显式 URL；同名同版本不会自动合并不同来源 |

## 9. 实现与验证入口

- [包管理规范](https://github.com/scoop-lang/scoop/blob/main/docs/specs/SCOOP-PACKAGE-SPEC.md)：第 4 节来源、第 6 节 lock、第 8 节读取协议、第 9 节打包与发布工具。
- [CLI 命令定义](https://github.com/scoop-lang/scoop/blob/main/compiler/pm/src/cli.rs)与[解析命令参数](https://github.com/scoop-lang/scoop/blob/main/compiler/pm/src/cli/resolve.rs)：当前实际可调用的命令。
- [索引结构](https://github.com/scoop-lang/scoop/blob/main/compiler/pm/src/sources/registry.rs)、[索引读取](https://github.com/scoop-lang/scoop/blob/main/compiler/pm/src/sources/registry/index.rs)、[已发布清单检查](https://github.com/scoop-lang/scoop/blob/main/compiler/pm/src/sources/registry/manifest.rs)、[下载与匹配](https://github.com/scoop-lang/scoop/blob/main/compiler/pm/src/sources/registry/fetch.rs)：格式和首次获取行为。
- [静态 registry 正式 fixture](https://github.com/scoop-lang/scoop/blob/main/tests/fixtures/driver/pm-registry/consume.py)：普通 HTTP 文件服务、传递依赖、共享下载、更新与 frozen 构建的完整示例。
- [M63 实施记录](https://github.com/scoop-lang/scoop/blob/main/docs/package-manager/PROGRESS.md)：已完成范围及已有验收边界。
