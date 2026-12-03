# 原子化提交技术规范

## 问题背景

当一个文件同时包含多个「提交变更组」时，直接 `git add <file>` 会把所有变更一次性暂存，破坏原子性。需要把同一文件的变更按组拆分，逐组提交。

## 核心方法

采用「记录 → 复原 → 逐组应用并提交」：

1. **记录**：对每个含多个提交变更组的文件，把每个组应用后的完整文件内容写入状态文件（用 `record` 子命令，命名自动包含文件基名、组序号与时间戳）。同时用 `snapshot` 保存文件最终的原始目标内容作为基准。
2. **复原**：把真实文件恢复到 HEAD 状态（`restore <file>`，底层为 `git show HEAD:<path>`）；未跟踪 / 新增文件用 `restore <file> --from <snapshot>` 从快照恢复。
3. **逐组应用并提交**：对每个提交变更组，用 `apply <file> <state-file>` 写入真实文件（`apply` 会自动备份覆盖前的内容），`git add <file>`，然后 `git commit -m "<message>"` 提交。
4. **校验**：全部组提交完成后，真实文件内容必须等于最初保存的原始目标内容（用 `verify` 核对）。

## 验证要求（强制）

对真实文件执行前，必须先在临时副本上完整演练：

- 运行 `scripts/atomic_helper.py preview <file> <state-file>...`。
- 脚本会：复制当前内容到临时目录 → 恢复为 HEAD 内容 → 依次应用各状态文件 → 执行三项校验：
  1. `states_distinct`：各状态文件内容互不相同（重复意味着漏组或重复记录）；
  2. `states_differ_from_head`：任何状态都不得等于 HEAD 内容（等于即该组无变化）；
  3. `final_matches_original`：末状态必须等于原始目标内容。
- 仅当全部校验通过（退出码 0）时，方可对真实文件执行。
- 任一校验失败（退出码 2）时中止，按校验项报告差异，不得继续。

## 临时文件管理

- 状态文件存放于系统临时目录（`tempfile.mkdtemp`），不放入仓库，避免污染工作区。
- 命名由 `record` 自动生成：`<文件基名>.group<序号>.<时间戳>.state`，便于追溯。
- 全部提交完成后用 `clean <tempdir>` 清理临时目录（脚本只删除系统 temp 内且带 `git-repo-manager-` 前缀的目录）；失败时保留并向用户报告路径，便于恢复。

## 与 git 的交互约束

- 仅使用 `git add`、`git commit` 暂存与提交。
- 提交一律 `git commit -m "<message>"`，不打开编辑器（非交互环境）。
- 复原文件使用 `git show HEAD:<path>`（由 `restore` 封装），不使用 `git checkout --`（避免影响其他文件）。
- 不使用 `git add -p` 交互式暂存（非交互环境下不可靠）。
- 不使用任何 force / hard reset 命令。
- 提交前检查 `repo_context.py` 输出的 `hooks.pre_commit`；pre-commit hook 拒绝提交时：立即停止后续提交 → 用 `snapshot` / `restore --from` 恢复真实文件 → 报告已完成的提交与 hook 错误 → 等待用户指示。不得绕过 hook（不使用 `--no-verify`）。
- 每次提交后立即核对 `git status`，确认预期变更已进入该提交。

## 失败回滚

任一环节失败时：

1. 立即停止后续提交。
2. 用保存的原始目标内容恢复真实文件（`restore <file> --from <snapshot>`，或取 `apply` 输出的备份路径）。
3. 报告已完成的提交与失败点，询问用户如何处理（保留已提交 / 回退已提交）。
4. 不自动执行 `git reset`，回退操作须由用户明确授权。

### 失败报告强制项（不可省略）

任一环节失败时，报告必须**显著**包含：

- 已提交 N 个 commit（列出每个的 `<sha>` + 类型 + subject）
- 失败在第 K 组，组内容摘要
- 真实文件当前状态（中间态 / 已恢复 / 已损坏）
- 可选恢复动作（按风险从低到高）：
  1. 保留已完成提交，继续剩余组（风险：剩余组可能依赖前 N 个组的中间状态）
  2. `git reset --soft <失败前的 HEAD>`（保留工作区，丢弃前 N 个 commit；**须用户授权**）
  3. `git reset --hard <失败前的 HEAD>`（丢弃工作区与 commit；**须用户授权，破坏性**）
- 默认行为：停在中间态，等待用户指示，不自动 reset

## 辅助脚本命令

```
python scripts/atomic_helper.py snapshot <file>                  # 保存当前内容，输出快照路径
python scripts/atomic_helper.py restore <file>                   # 恢复为 HEAD 内容
python scripts/atomic_helper.py restore <file> --from <snapshot> # 从快照恢复（未跟踪文件）
python scripts/atomic_helper.py record <file> <group-index>      # 当前内容存为状态文件（--dir 复用目录）
python scripts/atomic_helper.py apply <file> <state-file>        # 应用状态文件（自动备份当前内容）
python scripts/atomic_helper.py verify <file> <snapshot>         # 校验内容一致性
python scripts/atomic_helper.py preview <file> <state-file>...   # 临时副本完整演练（三项校验）
python scripts/atomic_helper.py clean <tempdir>                  # 清理临时目录
```
