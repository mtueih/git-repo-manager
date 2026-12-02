# 提交信息与语言判定规范

## 约定式提交格式

```
<type>[optional scope][!]: <description>

[optional body]

[optional footer(s)]
```

- `type`：提交类型，必填。
- `scope`：可选，标明影响范围（模块、文件、功能域）。
- `!`：可选，标记破坏性变更。
- `description`：简短描述，祈使语气，不加句号。
- `body`：可选，补充说明动机与前后对比。
- `footer`：可选，引用 issue、标注 BREAKING CHANGE。

规范原文参考 https://www.conventionalcommits.org/ 。

## 提交类型表

| 类型 | 含义 | 示例 |
|------|------|------|
| feat | 新增功能 | feat: 添加字体样式解析 |
| fix | 修复缺陷 | fix: 修复路径为空时的崩溃 |
| docs | 文档变更 | docs: 补充安装说明 |
| style | 格式 / 风格（不改变语义） | style: 统一引号风格 |
| refactor | 重构（不改变外部行为） | refactor: 拆分解析器 |
| perf | 性能优化 | perf: 缓存查找结果 |
| test | 测试相关 | test: 增加边界用例 |
| build | 构建系统 / 依赖 | build(deps): 升级 clap 至 4.5 |
| ci | CI 配置 | ci: 增加 Windows 构建矩阵 |
| chore | 杂项维护 | chore: 更新 .gitignore |
| revert | 回退提交 | revert: 回退 feat xxx |

类型判定以「变更对仓库的影响」为准，不以文件类型为准。

## 破坏性变更

满足任一条件时标记破坏性：

- 删除 / 重命名公开 API、配置字段、命令行参数。
- 改变默认行为，导致既有调用方需要修改。
- 数据格式或持久化 schema 不兼容变更。

标记方式：type 后加 `!`（如 `feat!: 移除旧接口`），并在 footer 写 `BREAKING CHANGE: <说明>`。

## 提交信息语言判定

按以下优先级判定，高优先级有结果即停止：

1. **过往提交使用的语言**（最高优先级）：检查 `git log -n 30 --pretty=format:%s`，统计主体语言。若最近提交明显以一种语言为主，采用该语言。
2. **项目注释与文档占比最高的语言**：检查源码注释、README、docs/ 下文档的主要语言。
3. **当前用户对话使用的语言**：采用用户本轮对话使用的语言。

**用户显式指定语言时**：直接采用用户指定语言，跳过上述全部判定。

### 语言判定要点

- 统计时忽略纯英文的技术术语、标识符、类型名。
- 同一提交信息中不得混用语言描述主体（专有名词与约定式提交前缀 `type:` 除外）。
- 约定式提交前缀（如 `feat:`、`fix:`）保持英文，不受语言判定影响。
- 若过往提交采用「英文类型 + 中文 subject」的混合形式，沿用该形式。

可借助 `repo_context.py` 输出的字段获取判定依据：

- 优先级 1（过往提交语言）：`recent_commit_subjects`（主题）与 `language_samples.commit_bodies`（正文）。
- 优先级 2（注释与文档语言）：`language_samples.doc_samples`（README/CHANGELOG/docs 采样）与 `language_samples.comment_samples`（源码注释采样）。
