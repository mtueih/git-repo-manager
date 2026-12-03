<div align="right">

[English](README.md) | **中文**

</div>

# git-repo-manager

管理本地 Git 仓库的 agent skill：智能原子化约定式提交、分支管理、语义化版本标签管理。

## 能力概览

| 能力 | 说明 |
|------|------|
| **智能提交** | 逐字符串理解变更意义，经四阶段分组（初步 → 基础 → 逻辑 → 提交），产出「一提交一类型」的原子提交；提交信息语言自动沿用项目既有语言。 |
| **分支管理** | 判定提交是否具有破坏性：破坏性提交落到合适的非主分支，非破坏性提交落主分支（除非仓库有特定规则）。 |
| **标签管理** | 语义化版本规范：根据上一标签以来的提交类型判定递增位，更新版本元信息文件，在主分支创建附注标签。默认不主动执行，仅在用户明确要求时执行。 |

全程遵守两条硬性约束：每一步都向用户报告；遇到异常或意图不明时中止协商，绝不猜测、绝不执行破坏性操作。

## 目录结构

```
git-repo-manager/
├── SKILL.md                 # Skill 入口：工作流、硬性约束、决策树
├── references/              # 按需加载的详细判据
│   ├── change-analysis.md    #   变更意义理解、忽略规则、IDE 目录处理
│   ├── change-grouping.md    #   四阶段分组判据 + 报告模板
│   ├── commit-message.md     #   约定式提交规范 + 语言判定
│   ├── atomic-commit.md      #   原子化拆分提交技术与安全校验
│   ├── branch-management.md  #   破坏性判定、目标分支规则
│   └── tag-management.md     #   语义化版本、版本递增、打标签流程
├── scripts/
│   ├── repo_context.py       #   只读采集仓库事实（JSON 输出）
│   └── atomic_helper.py      #   snapshot / restore / record / apply / verify / preview / clean
└── tests/                    # 两个脚本的 pytest 测试套件
```

## 环境要求

- Git
- Python 3.9+ —— 脚本仅用标准库，无第三方依赖
- pytest（仅运行测试时需要）

## 安装

把本目录复制到你的 agent skills 目录，例如：

```sh
# OpenCode / 类似 agent 框架
cp -r git-repo-manager ~/.config/opencode/skill/
```

然后在对话中对 agent 说「提交代码」「分析一下改了什么」「打个 v1.2.0 标签」「这个重构切个分支」即可。

## 对话中的典型用法

- **「分析变更」** —— 运行 `repo_context.py`，输出变更清单与分组报告。只读，不写仓库。
- **「提交」** —— 分析无异常后，按提交变更组逐组原子提交；真实文件改动前必须先在临时副本上通过 `preview` 演练。
- **「打 tag / 发布版本」** —— 依据 `commits_since_last_tag` 建议下一个语义化版本号，存在版本元信息则先更新并单独提交，再在主分支 HEAD 打附注标签。

### 脚本速查

```sh
# 采集仓库事实（stdout 输出 JSON）
python scripts/repo_context.py [--repo 路径] [--log-count N] [--diff-limit 单文件字节上限] [--no-diff]

# 原子提交辅助
python scripts/atomic_helper.py snapshot <file>
python scripts/atomic_helper.py record <file> <组序号> [--dir 目录]
python scripts/atomic_helper.py restore <file> [--from <snapshot>]
python scripts/atomic_helper.py apply <file> <state-file>     # 覆盖前自动备份
python scripts/atomic_helper.py verify <file> <snapshot>
python scripts/atomic_helper.py preview <file> <state-file>... # 任一校验失败退出码 2
python scripts/atomic_helper.py clean <临时目录>
```

> `--diff-limit` 限制的是**单文件** diff 字节上限（默认 `20000`），不是 diff 总量上限；`--no-diff` 可完全跳过 diff 采集。

## 安全保证

- `repo_context.py` 严格只读，所有 git 调用均为查询。
- `git reset --hard`、`git clean -fd`、`git push --force` 等破坏性命令永不自动执行。
- 原子提交必须先在临时副本上通过 `preview` 演练才能改动真实文件；`apply` 覆盖前自动备份。
- 敏感未跟踪文件（`.env`、私钥、凭据）会被标记并触发中止询问流程。
- 提交一律 `git commit -m`（非交互）；pre-commit hook 拒绝时中止流程，绝不使用 `--no-verify` 绕过。

## 开发

```sh
python -m pip install pytest
python -m pytest tests/
```

CI 在 Windows 与 Ubuntu 上、Python 3.9–3.12 范围内运行测试（`.github/workflows/ci.yml`）。
Python 3.9 固定在 `ubuntu-24.04` 上运行：该版本已 EOL，且在 `ubuntu-latest`（26.04）没有可用构建。

## 许可证

[MIT](LICENSE)
