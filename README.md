# scoop-lang.org

Scoop 编程语言的官方网站源码。纯静态站点，不依赖任何前端框架或 npm 包。

## 目录

- `src/layout.html` — 所有页面共用的外框（导航、页脚）。
- `src/platforms.toml` — 平台的中文名称、构建提示与源码选择条件。表格按此文件的顺序展示发行清单中的平台，新增平台即使尚未补写说明也会列出。
- `src/pages/` — 页面正文片段。首行是元数据注释，例如
  `<!-- title: 语言导览; nav: tour; layout: docs; description: … -->`；
  `layout: docs` 会加上自动生成的侧边目录；`layout: reference` 另加参考文档的章节导航与上一章/下一章链接，
  章节顺序由 `tools/build.py` 中的 `REFERENCE` 定义。`redirect: 目标` 把页面变为跳转页，用于保留旧地址。
- `src/pages/reference/` — 参考首页按写法和问题链接到规则小节。各章用 `layout: reference`。常用库页保留 `reference/stdlib.html` 网址，独立使用 `layout: docs`，不参与参考章节翻页。构建时 `{{reference-sections}}` 从参考各章的二、三级标题生成小节链接，用于首页筛选。
- `src/pages/api/` — 库 API 文档目录和跨库搜索页。目录直接展示库名、版本、目标平台和说明，仅搜索页加载符号索引。
- `guides/` — 从 Scoop 仓库迁入的用户指南与文档大纲，使用带 YAML front matter 的 Jekyll Markdown。
  `guides/_layouts/guide.html` 提供页面布局与指南导航，`guides/examples/` 保存指南示例。UI 教程现由 [Scoop 图书](https://book.scoop-lang.org/ui/) 维护。旧稿、截图与示例保留在仓库内，由 `_config.yml` 排除，完整构建时用 `tools/build.py` 中的 `BOOK_CHAPTERS` 为旧地址生成跳转。
- `_config.yml`、`Gemfile`、`Gemfile.lock` — Jekyll 配置与固定的 Ruby 依赖；指南输出到 `dist/guides/`。
- `examples/` — 页面中嵌入的示例程序（唯一来源），`NAME.out` 是记录的运行输出。
  在页面中用 `{{example NAME}}` 嵌入代码和输出，`{{example NAME nooutput}}` 只嵌入代码，`{{output NAME}}` 可在其他位置单独展示 `examples/NAME.out`。`examples/` 中找不到时再查找 `guides/examples/`。单文件示例放在 `examples/NAME.scoop`。项目示例放在 `examples/NAME/`，同时提供 `Cone.toml` 和 `src/main.scoop`，输出仍放在 `examples/NAME.out`。
- `assets/` — 样式、Scoop 语法高亮与页面脚本、logo。
- `tools/build.py` — 生成官网页面并调用 Jekyll，统一输出到 `dist/`。构建时从工具链索引读取发行版，并从同版目标包提取 API 文档。
- `tools/registry_docs.py` — 获取官方 registry 的库清单，按目标调用 `scoop doc`。`tools/api_catalog.py` 将各目标和工具链自带的文档合并到 `dist/api/`。
- `install.sh` — macOS Apple Silicon／Linux x86-64 和 ARM64 安装脚本，构建时原样复制到 `dist/install.sh`。
- `install.ps1` — Windows x64 PowerShell 安装脚本，构建时原样复制到 `dist/install.ps1`。
- `tools/publish_release_index.sh` — 发布打包生成的 manifest 与显式 latest 指针。
- `tools/tests/test_install.py` — 用本地 HTTP 服务和隔离用户目录验证 bootstrap 参数、PATH 配置与失败退出。
- `tools/tests/test_install_ps1.py` — 仅在 Windows 运行：用本地 HTTP 服务和隔离的 `USERPROFILE` 验证 `install.ps1`。
- `tools/check_examples.py` — 用 `scoop` 编译运行官网和指南示例，并与 `.out` 比对。
- `tools/check_reference.py` — 用 `scoop check` 检查参考文档中的每个 Scoop 代码块。
- `tools/tests/test_build.py` — 使用本地 HTTP 服务验证版本切换、模板替换和 API 文档归档校验。

## 构建

需要 Python 3.11 或更新版本、Ruby 和 Bundler。本地使用 Ruby 4.0 与 Jekyll 4.4 验证；macOS 自带的旧 Ruby 不适用，可以通过 Homebrew 安装：

```sh
brew install ruby
export PATH="$(brew --prefix ruby)/bin:$PATH"
```

在本站目录安装依赖：

```sh
bundle config set --local path vendor/bundle
bundle install
```

日常预览默认只下载工具链自带的 API 文档，无需安装 Scoop。要预览全部库，见[发布用的 API 文档](#发布用的-api-文档)。

```sh
python3 tools/build.py
python3 -m http.server -d dist 8000
```

### 发行信息如何更新

`tools/build.py` 每次构建先通过 HTTPS 读取[工具链索引](https://release.scoop-lang.org/latest.toml)，再读取其中 `manifest` 指向的固定清单。所有页面共用这一次解析的结果。页面模板使用 `{{release}}`、`{{manifest}}`、`{{host-count}}` 和 `{{target-count}}` 引用版本号、清单地址、宿主数和目标数。`{{host-rows}}` 和 `{{target-rows}}` 按清单生成平台列表，并显示各宿主的默认目标和最低版本。库依赖坐标有自己的版本，单文件的 `//! dep:` 必须指定精确版本。

构建需要联网。索引不可用、格式错误或清单与版本不一致时构建失败，线上站点保留上一次成功的结果。浏览器直接显示静态页面，无需跨域请求发行服务器。

```sh
python3 tools/build.py --print-release  # 只查询 latest.toml，无需 Ruby
python3 tools/build.py --no-api         # 预览页面和指南，跳过目标包下载
python3 tools/build.py --api-docs /path/to/scoop-doc-output  # 使用本地 API 文档
```

## 工具链安装入口与发布索引

官网脚本只探测宿主、下载独立的 [scoopup](https://github.com/scoop-lang/scoopup)，并把参数传给 `scoopup toolchain install`。组件选择、版本管理和文档生成由安装器负责。

引导脚本从 [`installers/latest.toml`](https://release.scoop-lang.org/installers/latest.toml) 读取本机宿主的安装器路径、文件大小和 SHA-256，校验下载内容和安装器报告的版本后再执行安装。索引缺少本机宿主、下载失败或校验不符时，脚本退出并保留已有安装器。安装成功后，脚本更新管理目录下的 `bin/scoopup`。

发布索引中的 `scoopup_path` 指向 `<version>/scoopup-<host>`（Windows 加 `.exe`）。`path` 保留旧版 `scoop-install` 使用的文件名，两个地址提供相同的二进制。只有 `path` 的镜像也可以直接使用新文件名。迁移已有安装由 `scoopup` 负责，脚本不再注册外部子命令。

安装器和工具链独立发布。省略工具链版本时，`scoopup` 通过根目录的 [`latest.toml`](https://release.scoop-lang.org/latest.toml) 选择工具链。指定工具链版本不会固定安装器版本。

```sh
curl -fsSL https://scoop-lang.org/install.sh | sh
curl -fsSL https://scoop-lang.org/install.sh | sh -s -- --target x86_64-unknown-linux-musl
```

```powershell
irm https://scoop-lang.org/install.ps1 | iex
& ([scriptblock]::Create((irm https://scoop-lang.org/install.ps1))) --target x86_64-w64-windows-llvm-mingw-ucrt
```

默认安装目录为 `~/.scoop`；`--home DIR` 或 `SCOOP_HOME` 可覆盖。`SCOOP_NO_MODIFY_PATH=1` 跳过持久化 PATH。`SCOOP_DIST_SERVER` 或 `--dist-server URL` 指定安装器和工具链共用的镜像根，命令行优先。直接设置 `SCOOP_INSTALL_URL` 时，脚本按指定 URL 下载安装器，跳过安装器索引及其校验，仅用于可信的自定义安装器。详细使用方式见 [快速开始页面](src/pages/docs/install.html)。

打包仓库生成完整 TOML manifest，显式关联每个 host 的 toolchain、每个 triple 的完整 target，含各归档的大小与 SHA-256。格式见 [发行索引合同](https://github.com/scoop-lang/scoop/blob/main/docs/distribution/MANIFEST.md)。新发行的宿主工具链放入 `<release-dir>/{macos,linux,windows}/` 对应目录，旧清单中的可选 tooling 归档位于 `<release-dir>/shared/`。每个目标只上传一次，包含鸿蒙在内的全部目标包放入 `<release-dir>/targets/`。早期按宿主分组的固定清单保留原路径。上传完成后发布索引。

```sh
# RELEASE_DIR 取本次上传的归档目录名
python3 tools/publish_release_index.py /path/to/manifest.toml --release-dir "$RELEASE_DIR" --latest --dry-run
python3 tools/publish_release_index.py /path/to/manifest.toml --release-dir "$RELEASE_DIR" --latest
```

需要 Python 3.11+。`tools/publish_release_index.sh` 是同一命令的 shell 入口。脚本按 manifest 中的关系改写归档 URL，不扫描 bucket 或从文件名推断组件；不会代为上传归档。固定入口为 `versions/<version>.toml`，只有显式 `--latest` 才更新 `latest.toml`。固定索引使用条件写入：内容相同可以重试，版本已指向其他构建时拒绝覆盖，并保留 latest。重打包必须使用新版本。

`--dry-run` 只在 `tmp/release-index/` 生成结果，不读取凭据、不访问网络。实际发布沿用 `SCOOP_RELEASE_R2_KEY_ID`、`SCOOP_RELEASE_R2_SECRET`、`SCOOP_RELEASE_R2_ENDPOINT`，bucket 默认为 `scoop-releases`，公开域名为 `release.scoop-lang.org`。工具链先上传组件归档，再发布固定 manifest，最后更新根目录的 `latest.toml`。安装器的发布流程先将各宿主二进制和 `SHA256SUMS` 放在 `installers/<installer-version>/`，再为稳定版更新 `installers/latest.toml`。后续安装器升级无需改动官网脚本。

```sh
sh -n install.sh tools/publish_release_index.sh
python3 -m unittest discover -s tools/tests -v
```

测试使用仓库 `tmp/`、隔离用户目录、真实 curl／PowerShell 和本地 HTTP 服务，覆盖安装器索引、下载校验、参数转发、PATH、失败退出与发布索引；不下载真实工具链。安装器自己的组件与代理验收位于独立仓库，最终真实发行验收在 Scoop 仓库记录。Windows 测试保存并恢复测试涉及的用户 PATH。

指南入口为 `http://localhost:8000/guides/index.html`。单独修改指南时，可以在完成一次完整构建后运行 `bundle exec jekyll build`，或用 `bundle exec jekyll build --watch` 持续更新 `dist/guides/`；保留上述 HTTP 服务即可预览。Jekyll 单独构建只输出指南，官网页面、共享 assets 和 API 仍由 `tools/build.py` 准备。

## 编写指南

在 `guides/` 下新建 Markdown 文件，正文前写 YAML front matter：

```yaml
---
title: 指南标题
description: 一句话说明本文能帮助读者完成什么。
permalink: /topic.html
order: 30
---
```

`layout: guide` 由配置默认提供。`order` 控制侧边导航顺序；需要简短的导航名称时，增加 `nav_title`。所有指南页面使用平级 `/guides/*.html` 地址，`permalink` 不要再次加 `/guides`。

正文使用普通 Markdown，保留自己的一级标题。链接其他指南时使用 `{{ '/topic.html' | relative_url }}`，生成的链接会带上配置中的 `/guides` 前缀；链接编译器文档时使用 Scoop 仓库的 GitHub 地址。计划中的文章只记录在 `guides/OUTLINE.md`，完成后再添加页面与目录入口。

完整示例放在 `guides/examples/`，在代码围栏内用 `{% include_relative examples/NAME.scoop %}` 引用同一份源码，避免网页和可下载示例不一致。需要运行比对的示例增加 `.out`，所需参数在 `tools/check_examples.py` 的 `ARGS` 中配置。

## 验证示例

修改示例或升级工具链后：

```sh
export PATH="$HOME/.scoop/bin:$PATH"
python3 tools/check_examples.py            # 全部示例
python3 tools/check_examples.py json math  # 指定示例
python3 tools/check_examples.py word-stats # 指南中的文本统计程序
python3 tools/check_examples.py --update   # 用实际输出重写 .out
```

没有 `.out` 的示例（如会一直运行的 HTTP 服务）只检查能否编译。

参考文档中的代码块直接写在页面里，修改参考文档或升级工具链后运行：

```sh
python3 tools/check_reference.py              # 全部参考页
python3 tools/check_reference.py types ffi    # 指定页面
```

默认将每个代码块作为单文件程序检查。含 `fun main` 的按原样检查，否则依次尝试作为顶层声明、作为 `main` 中的语句。演示编译错误的代码块在 `<pre>` 上标注 `data-check="error"`，项目示例标注 `data-project="NAME"`，复用 `examples/NAME/Cone.toml` 检查源码。依赖额外文件、无法单独检查的片段标注 `data-check="skip"`。

更新技术说明时，以 Scoop 仓库当前 `docs/specs/`、CLI 定义、[官方 registry](https://registry.scoop-lang.org/index.html) 和 [基础库源码](https://github.com/scoop-lang/scoop-base-cones) 为依据，区分已实现能力与后续设计；历史里程碑中的后端名称和旧工具包说明可能已经过时。修改共享示例后重新验证，构建时嵌入源码与实际预期输出。构建脚本自动提取同版 API 文档，无需手动修改 `dist/api/`。

## 部署

本站通过 [Release website](.github/workflows/release.yml) 工作流发布到 GitHub Pages，正式地址为 <https://scoop-lang.org>。以下事件会发布网站：

- 推送到 `main`。
- 每天北京时间 08:17 刷新 registry 清单并构建网站。其余时段每 4 小时对比工具链索引和线上 `/release.txt`，版本变化时提前更新。
- 发布正式 GitHub Release，构建该 Release 的 tag；预发布版本不会上线。
- 在 Actions → Release website → Run workflow 中选择分支并手动运行。

Release website 和共用的 [Pages 工作流](.github/workflows/publish-pages.yml) 只使用 Ubuntu。构建采用 Python 3.13、Ruby 4.0 和 `Gemfile.lock`，由 `tools/build.py` 生成完整的 `dist/`。构建失败不会替换线上网站。部署串行执行，无需 PAT、部署密钥或 `gh-pages` 分支。

### 发布用的 API 文档

每次实际发布网站时，Release website 都从 Linux 文档开始。它运行一次 `scoop pm search --refresh --json`，为[官方 registry](https://registry.scoop-lang.org/index.html) 中每个未撤回的库选取一个版本。包管理器优先选择稳定版，只有预览版时使用最新预览版。可执行包不列入目录。每个库按 Linux、macOS、Windows、iOS 的顺序选取首个受支持的目标。工具链自带的两个库使用 Linux 文档。

| Actions 工作流 | 运行方式 | 发布范围 |
| --- | --- | --- |
| [Release website](.github/workflows/release.yml) | 按上面的事件运行 | 只生成 Linux 文档，建立新一轮目录和搜索索引 |
| [Publish macOS and iOS API docs](.github/workflows/macos-api.yml) | 手动选择 `main` | 在 `xcode-27` 上用 Apple SDK 生成 macOS 和 iOS 文档 |
| [Publish Windows API docs](.github/workflows/windows-api.yml) | 手动选择 `main` | 在 Ubuntu 上使用目标包自带的 LLVM-MinGW SDK 交叉生成 Windows 文档，另外在 Windows 上测试 PowerShell 安装器 |

补发平台文档时，等 Release website 成功后，在 Actions 中打开对应工作流，选择 **Run workflow** 和 `main`。两个手动工作流可以按任意顺序运行。排队等构建机和生成文档都在部署队列之外，不会阻塞官网。每次新的 Linux 部署都会清空上一轮的补充平台，即使版本号相同也需要重新手动发布。只检查版本并跳过构建的定时任务不改变线上内容。

GitHub Pages 每次替换整站。`tools/api_publication.py` 从最近一次成功部署的 `published-api` 读取官网提交对应的 Linux 构建编号、完整清单和各平台的运行编号。手动工作流沿用这份清单，进入部署队列后再次读取当前记录。只合并同一轮的 `registry-linux`、`registry-macos` 和 `registry-windows` 产物，重新生成目录及搜索索引。重复发布某个平台仅替换该平台。官网提交、Linux 构建编号、工具链、库或生成器清单不匹配时停止发布。发布记录和源文档产物保留 7 天，过期后先运行 Release website。

各目标使用精确版本生成临时项目并运行 `scoop doc --locked`。指向目录或包外文件的 README 链接只在临时包缓存中改写。Linux 在工具链版本、清单和生成脚本均未变化时复用缓存。拉取请求运行测试和普通预览构建，跳过全量编译和部署。

#### 本地预览

下载同一次 Linux 发布的 `registry-linux` 产物并解压到 `tmp/registry/`。在网站仓库根目录运行以下命令即可预览 Linux 目录。第一步会把临时清单缩减为 Linux 库，保留在 `tmp/publication.json` 里的清单仍然完整。

```sh
GITHUB_RUN_ID=1 python3 tools/api_publication.py linux
python3 tools/build.py --registry-docs tmp/registry
```

从源码预览全部目标时，两个环境都需要安装 `python3 tools/build.py --print-release` 对应的工具链和各自的目标。`scoop doc` 会编译依赖中的原生代码，macOS 需要 Xcode，Ubuntu 需要安装[发布工作流](.github/workflows/release.yml)中列出的 EGL、GTK、CUPS 和 FFmpeg 等开发包。使用全新的临时目录，保留这次生成的完整清单。

```sh
# Generate one catalog and copy it to the same path on both hosts.
python3 tools/registry_docs.py tmp/full --snapshot

# Linux x86-64
python3 tools/registry_docs.py tmp/full --target x86_64-unknown-linux-gnu
python3 tools/registry_docs.py tmp/full --target x86_64-w64-windows-llvm-mingw-ucrt

# macOS Apple Silicon
python3 tools/registry_docs.py tmp/full --target aarch64-apple-darwin --target aarch64-apple-ios

# Combine all four target directories alongside the original catalog.json.
python3 tools/build.py --registry-docs tmp/full
```

构建脚本按发行清单中 `targets` 和 `archives` 的关联定位目标包，优先使用 `x86_64-unknown-linux-gnu`，没有该目标时使用清单中首个宿主的默认目标。核对文件大小与 SHA-256 后，从 `docs/<target-triple>/` 提取 `scoop.core` 和 `scoop.test` 的公开文档。合并时保留各目标内的依赖链接，目录和搜索只收录每个库选定的平台。

本机已安装的文档位于 `~/.scoop/toolchains/<version>-<host>/docs/<target-triple>`。用 `scoopup show` 查看所选工具链根目录。预览时可以用 `--api-docs` 指定该目录下的一份目标文档。无需在网站仓库中维护 API 压缩包。

### 首次配置 GitHub Pages

1. 将包含工作流的代码推送到 `scoop-lang/scoop-lang.org` 的 `main` 分支。
2. 打开仓库的 [Settings → Pages](https://github.com/scoop-lang/scoop-lang.org/settings/pages)，在 **Build and deployment → Source** 中选择 **GitHub Actions**。
3. 在同页的 **Custom domain** 中填写 `scoop-lang.org` 并保存，然后再修改下文的 DNS 记录。Actions 发布使用此设置绑定域名，仓库里的 `CNAME` 文件不起绑定作用，因此这里不添加该文件。
4. 检查 **Settings → Environments → github-pages** 的部署分支规则：允许 `main`；如果使用 Release 发布，还需要允许相应的 tag，例如 tag 规则 `v*`。手动运行也必须选择允许部署的分支。
5. 打开 [Actions](https://github.com/scoop-lang/scoop-lang.org/actions/workflows/release.yml) 手动运行一次。若首次推送发生在启用 Pages 之前，配置完成后重新运行失败的工作流即可。

工作流使用 `actions: read` 读取同一仓库的文档产物，部署 job 单独声明 `pages: write` 和 `id-token: write`。若仓库限制了允许使用的 Actions，需要允许 `actions/*` 与 `ruby/setup-ruby`。

以上流程使用 GitHub 官方的[自定义 Pages 工作流](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)，不会对生成后的 HTML 再执行默认 Jekyll 构建。

### 配置域名 DNS

在域名服务商处为 `scoop-lang.org` 添加以下记录；`@` 表示根域名，每个 IP 各建一条记录：

| 类型 | 主机名 | 值 |
| --- | --- | --- |
| A | `@` | `185.199.108.153` |
| A | `@` | `185.199.109.153` |
| A | `@` | `185.199.110.153` |
| A | `@` | `185.199.111.153` |
| CNAME | `www` | `scoop-lang.github.io` |

`www` 指向组织对应的 Pages 域名，不带仓库名或路径；GitHub 会将 `www.scoop-lang.org` 重定向到配置的 `scoop-lang.org`。替换服务商为 `@`、`www` 创建的冲突停车记录，保留邮件等其他用途的 DNS 记录。

需要 IPv6 时，再添加以下四条 `AAAA` 记录，并保留上面的 `A` 记录：

| 类型 | 主机名 | 值 |
| --- | --- | --- |
| AAAA | `@` | `2606:50c0:8000::153` |
| AAAA | `@` | `2606:50c0:8001::153` |
| AAAA | `@` | `2606:50c0:8002::153` |
| AAAA | `@` | `2606:50c0:8003::153` |

DNS 生效、GitHub 签发证书后，在 Settings → Pages 勾选 **Enforce HTTPS**。DNS 传播和 HTTPS 选项出现可能需要最多 24 小时。记录值与域名绑定规则见 GitHub 的[自定义域名说明](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site)。

可以用以下命令检查解析：

```sh
dig +short scoop-lang.org A
dig +short www.scoop-lang.org CNAME
```

发布后检查首页、`/guides/index.html`、`/guides/registry.html` 与 `/api/index.html`。本站按自定义域名的根路径发布；`_config.yml` 中的 `baseurl: /guides` 是指南路径，绑定域名时不需要修改它。

`dist/` 也可以部署到其他静态文件服务器；应上传完整目录，包含官网、指南、assets 与 API 文档。
