---
name: multi-role-judge
description: 当用户要求「多角色判断/用多角色/多角色做/多角色跑/多角色评审/让几个角色判断一下」执行某个任务时，自动启用执行/验收分离流水线：implementer 产出、verifier 独立验收、链式自动唤醒、append-only 账本硬约束。若只是普通问答、查资料、盯盘或一步能做完的小操作，不要用本技能。
---

# 多角色判断（执行 / 验收分离流水线）

用户说出触发词时，把当前任务交给一支「执行者 + 独立验收者」的小队自动跑完，用户只在启动前确认一次验收标准。

本技能自带账本 CLI（同目录 `ledger_cli.py`），自包含、换工作区可用。机制是代码级强制，不靠 agent 自觉：append-only JSONL + SHA-256 hash chain + CAS(expected_revision) + 角色硬校验。

## 1. 何时用 / 不何时用

**用**：用户明确要求多个角色参与判断或执行某项任务，原话含「多角色判断 / 用多角色 / 多角色做 / 多角色跑 / 多角色评审 / 让几个角色判断一下」等。

**不用**：普通问答、查资料、盘中盯盘、改配置、删除/覆盖文件、一步能做完的小操作；用户没说多角色时不得自作主张启用。

## 2. 必需输入与推断规则

从用户原话和任务性质推断三件事：任务目标、交付物绝对路径、验收标准。交付物路径按用户全局规矩：成品放 `D:\DeepSeek\<项目>\交付\`，中间产物放 `工作\`。

TIA / PLC 任务即使触发，也仍只在 `D:\DeepSeek\TIA-Skill\bridge` 工作区做，按 `tia-plc` 技能和知识库核对，验收证据优先手册原文。

## 3. 启动播报（唯一保留的确认点，不可省）

推断出验收标准后，**在启动流水线之前**，用下面固定格式报给用户过目一次，经确认后再启动：

```
【多角色判断·启动】
任务：<目标>
执行：implementer → 验收：verifier（如需多视角则加 reviewer）
交付物：<绝对路径>
验收标准：1）<可核对判据>  2）<可核对判据>  ...
确认后我启动链头，之后全自动跑到 verifier 终报，中间不再打断你。
```

- 验收标准必须是可核对判据（文件存在/行数/内容一致/命令输出匹配），不得写「质量好」这类主观词。
- 这个确认点是给用户一个可见的启动信号，让他明确知道流水线真的在跑，不得当成多余确认优化掉。
- 用户确认后，其余环节不再逐项问；大任务拆成多个可独立验收子任务。

## 4. 工作步骤

每次任务在**当前工作区**建一个独立子目录（默认 `工作\<任务名>\`），把 `ledger_cli.py` 复制到该目录，账本 `ledger.jsonl` 只在这个目录生成，不污染技能目录。

1. 初始化并建任务（lead）：
   ```
   cd "<工作子目录>" && PYTHONIOENCODING=utf-8 python ledger_cli.py init
   PYTHONIOENCODING=utf-8 python ledger_cli.py create --task <ID> --subject "<目标>" --owner implementer --verifier verifier --actor lead
   ```
2. **先建验收 agent**（关键，不能省）：`subagent(name=verifier)`，指令包含：等任务进入 submitted（`get`）→ **独立读回/跑通核对**（不许照抄执行者证据）→ accept 或 reject（expected-revision=3，附自己核对的证据）→ **自己用 `send_message` 报 lead 终报**。禁止它调用 claim/submit。原因：`send_message` 只能发给已存在的 agent，若验收 agent 未先创建，执行者的自动唤醒会报 `unavailable`（2026-12-05 实测踩坑）。
3. 再建执行 agent：`subagent(name=implementer)`，指令包含：claim（expected-revision=1）→ 产出交付物 → submit（expected-revision=2，附证据）→ **自己用 `send_message` 唤醒已存在的 verifier**（告诉它任务 ID、revision、交付物绝对路径、账本目录）。禁止它调用 accept/reject/reopen，禁止发消息给任何非本任务验收者（串链会污染别的任务）。
4. lead 只发一条消息给 implementer 启动链头，然后 `wait_agent` 等 verifier 终报；中间不催、不代做、不参与执行或验收。
5. 收到终报后复核：`python ledger_cli.py verify-chain` 和 `python ledger_cli.py list`，确认链完整、任务 accepted/rejected，把结论与产物绝对路径报用户。

链头只需启动一次，之后 implementer 完成自动唤醒 verifier，verifier 完成自动报 lead。只有任务本身明确要求架构/安全/体验等多视角评审时才加第三个 `reviewer`，默认不加以节省 token。

## 5. CLI 命令参考

```
init                                       # 清空账本（每个新工作子目录首次）
create --task T --subject S --owner O --verifier V --actor lead
get    --task T                            # 看当前状态与 revision
claim  --task T --actor O  --expected-revision N
submit --task T --actor O  --expected-revision N --evidence "证据"
accept --task T --actor V  --expected-revision N --evidence "证据"
reject --task T --actor V  --expected-revision N --evidence "原因"
reopen --task T --actor V  --expected-revision N
list                                       # 所有任务当前状态
verify-chain                               # 校验 hash chain 完整性
```

revision 每次成功变更 +1，严格从 `get` 返回值取，不可用记忆中的旧值。

## 6. 硬约束（CLI 代码级强制）

- `owner != verifier`；执行者不能 accept/reject，验收者不能 claim/submit。
- 每次变更带精确 `expected_revision`，陈旧值报 `CAS_CONFLICT`。
- submit/accept 必须附 `evidence`，验收证据必须是 verifier 自己核对的结果，不许照抄执行者证据。
- append-only hash chain 防篡改，篡改报 `CHAIN_TAMPERED`。
- 越权分别报 `NOT_VERIFIER` / `NOT_OWNER` / `SAME_ACTOR`。

## 7. 验收与失败处理

- **成功**：`verify-chain` 返回 `ok:true`，`list` 中任务 `status=accepted`，verifier 终报含独立核对证据。
- **打回**：`status=changes_requested`（reject），由 lead 按 verifier 给的原因重新启动执行环节。
- **异常**：出现 `CAS_CONFLICT` 说明 revision 取旧了，重新 `get` 再操作；出现 `CHAIN_TAMPERED` 说明账本被改动，停止并报告用户，不要试图改账本修复。

## 8. 停手点（不因"多角色"绕过）

删除/覆盖用户已有文件、改系统（注册表/服务/电源/驱动/启动项）、花钱、需用户物理操作、安装任何东西——照常按用户全局硬规矩停手确认。本技能零安装、不装插件，不触发安装确认。
