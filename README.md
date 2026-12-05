# dsh-plugin-multi-role-judge

把「做的人与验收人分离」做成可复用技能：执行者产出、独立验收者核对、链式自动唤醒、append-only 账本硬约束。零依赖、纯 Python 标准库。

## 收录声明

本项目授权 [DSH Plugin](https://dsh-plugin.org/) 收录本仓库，并在该站展示插件信息。

## 它解决什么
DSH 原生 `subagent` 能让多个 agent 协作，但没有"做的人不能验收自己干的活"的强制机制。本技能用一个账本 CLI 把这条规矩变成代码级硬约束，而不是靠模型自觉：

- 身份锁：`owner != verifier`，执行者不能 accept/reject，验收者不能 claim/submit
- 版本锁（CAS）：每次状态变更带 `expected_revision`，陈旧值报 `CAS_CONFLICT`
- 证据锁：submit/accept 必须附 `evidence`
- 防篡改：append-only JSONL + SHA-256 hash chain，改动历史报 `CHAIN_TAMPERED`

## 文件
- `SKILL.md` — 技能定义（触发词、启动播报、角色拓扑、链式唤醒、停手点）
- `ledger_cli.py` — 账本 CLI，唯一合法状态入口
- `self_test.py` — 自检脚本（闭环 + 越权拦截，全部本地，不联网）

## 安装

```bash
dsh plugin --profile web add dsh-plugin-multi-role-judge
# 或本地目录安装：Plugins > Add plugin > 选择本目录
```

安装后重启 dsh web，技能通过 `customSkillDirs` 挂载，全局可用。也可以只把 `skills/multi-role-judge/` 复制到 `~/.dsh/skills/multi-role-judge/`（全局）或 `<工作区>/.dsh/skills/multi-role-judge/`（工作区级），DSH 会在新会话自动加载。

用户说「多角色判断 / 用多角色 / 多角色跑 / 让几个角色判断一下」时触发。启动前技能会先报一次验收标准供用户确认（这是唯一保留的确认点，也是可见的启动信号），确认后全自动跑到验收终报。

## 快速开始
```bash
cd <工作子目录>
cp <skill-dir>/ledger_cli.py .
python ledger_cli.py init
python ledger_cli.py create --task T1 --subject "目标" --owner implementer --verifier verifier --actor lead
python ledger_cli.py claim  --task T1 --actor implementer --expected-revision 1
python ledger_cli.py submit --task T1 --actor implementer --expected-revision 2 --evidence "证据"
python ledger_cli.py accept --task T1 --actor verifier --expected-revision 3 --evidence "独立核对结果"
python ledger_cli.py verify-chain
python ledger_cli.py list
```
revision 每次变更 +1，严格从 `get` 返回值取。Windows 下建议 `PYTHONIOENCODING=utf-8`。

## 链式自动唤醒协议
```
先创建 verifier agent（重要：send_message 只能发给已存在的 agent）
再创建 implementer agent
lead 发一条消息启动 implementer
  → implementer: claim → 产出 → submit → 自己 send_message 唤醒 verifier
    → verifier: get → 独立核对 → accept/reject → 自己 send_message 报 lead
```
禁止执行者给非本任务验收者发消息（会串链污染）。

## 实测
2026-12-05 两轮并行实测，四个任务全部 accepted、账本链完整：
- superpowers / firecrawl 尽调（第 1 轮）
- AFFiNE / OpenVINO 尽调（第 2 轮，含 AFFiNE license=NOASSERTION 识别）

验收者独立用 GitHub API 复核数字，未照抄执行者证据。

## 分离的真实边界（诚实）
- ✅ 身份分离、权限分离（代码级强制）、认知独立（实测验收者独立核对）
- ❌ 无文件系统级隔离（两个 agent 同一工作目录、同一账本文件，靠字段区分）
- ❌ CLI 强制"附 evidence"但无法验证 evidence 真伪；认知独立靠流程约定 + 实测，非代码 100% 保证

## 许可证
MIT — 见 LICENSE。
