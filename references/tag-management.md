# 标签管理与语义化版本规范

## 执行原则

- 标签管理默认**不主动执行**，仅提供建议。
- 仅在用户明确指定时执行（如「打个 v1.2.0 标签」「发布版本」）。
- 用户未指定版本号时，依据语义化版本规范与仓库变更给出建议，经用户确认后执行。

## 语义化版本规范

版本号格式：`MAJOR.MINOR.PATCH`，可附加预发布与构建元数据：

- **MAJOR**：做了不兼容的 API 修改。
- **MINOR**：做了向下兼容的功能性新增。
- **PATCH**：做了向下兼容的问题修正。
- 预发布版本：`MAJOR.MINOR.PATCH-alpha.1`、`-rc.1` 等，优先级低于关联的正常版本。
- 构建元数据：`+build.123`，不影响版本优先级。

规范原文参考 https://semver.org/ 。

## 版本号递增判据

依据自上一个版本标签以来的提交类型判定：

| 存在提交类型 | 递增位 |
|--------------|--------|
| 含 BREAKING CHANGE / `!` 标记 | MAJOR +1，MINOR / PATCH 归零 |
| 含 `feat` | MINOR +1，PATCH 归零 |
| 仅含 `fix`、`perf` 等 | PATCH +1 |
| 仅文档、格式、测试等 | 询问用户是否需要发版 |

判定依据直接取 `scripts/repo_context.py` 输出的 `commits_since_last_tag` 字段：`types`（类型统计）、`breaking_subjects`（破坏性提交）、`non_conventional_subjects`（非约定式提交，无法自动归类时询问用户）。查询上一版本标签对应 `latest_tag` 字段（或 `git describe --tags --abbrev=0`）。

## 其他版本规范

- 项目已采用其他版本号规范（如 CalVer、日期版本、自定义编号）时，除非用户特别说明，否则不涉及标签管理工作。
- 用户特别说明时，在其现有规范上提供建议与协助，不强制转换为语义化版本。

## 打标签流程

1. **确认主分支**：切换到主分支（见 `branch-management.md`）。新标签总是打在主分支上。
2. **检查版本元信息**：运行 `scripts/repo_context.py`，查看 `version_files` 字段，识别仓库中记录版本号的位置（脚本覆盖：package.json、Cargo.toml、pyproject.toml、setup.py/setup.cfg、go.mod、pom.xml、build.gradle(.kts)、gradle.properties、composer.json、Gemfile、deno.json、mix.exs、Info.plist、VERSION、VERSION.txt、version.txt、*.csproj/*.fsproj/*.vbproj、*.podspec 等；清单以脚本输出为准）。
3. **更新版本号**：若存在版本元信息，把其中的版本号更新为新版本号。
4. **创建专门提交**：提交内容仅包含版本号改动，提交信息遵循约定式提交（如 `chore(release): bump version to 1.2.0`）。
5. **打标签**：在该提交上打标签 `v<版本号>`（如 `v1.2.0`）。使用附注标签：`git tag -a v1.2.0 -m "Release v1.2.0"`。
6. **报告**：输出版本号判定依据、更新的文件、提交信息与标签名。

## 约束

- 不在非主分支打版本标签。
- 不为同一个版本号重复打标签；已存在时询问用户处理方式。
- 不自动 push 标签到远程（除非用户明确要求）。
- 版本元信息不存在时，跳过步骤 3-4，直接在当前主分支 HEAD 打标签，并在报告中说明仓库未发现版本元信息。
