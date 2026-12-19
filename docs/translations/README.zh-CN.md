<div align="center">

<img src="../media/banner.svg" alt="OntologyEX 从代码库映射结账、退款、结算及其依赖的服务与外部供应商。" width="100%">

**从代码库还原真实业务运作——每一项发现都精确关联到源码行号，并通过五重形式化与一致性验证。**

[English](../../README.md) · **简体中文** · [日本語](README.ja-JP.md) · [한국어](README.ko-KR.md)

**[打开 Next.js + Stripe 实时交互示例](https://new1direction.github.io/OntologyEX/docs/examples/nextjs-subscription-payments.html)** ·
**[打开 Saleor 电商交互示例](https://new1direction.github.io/OntologyEX/docs/examples/saleor.html)** ·
**[文档首页](../README.md)**

</div>

---

## 为什么仅有 `grep` 或纯 AST 代码图谱还不够？

<img src="../media/before-after.svg" alt="原始 grep / 纯 AST 代码图谱 vs OntologyEX 业务与策略验证图谱" width="100%">

大多数代码图谱工具只能回答「哪个文件调用了哪个函数」，却无法回答：
- **钱是怎么流转的？** 客户从点击订阅、Stripe Webhook 回调到数据库状态变更的完整链路在哪里可能中断？
- **业务规则允许这次操作吗？** 当单笔退款上限从 `2,000` 降为 `1,000` 时，AI Agent 能否在执行前被 `PreToolUse` 护栏拦截？
- **源码未说明的边界在哪里？** 谁有权审批异常退款？`check_answerable` 会明确标记 `OPEN_QUESTION`（引用 `requirements.md:23`），而不是让大模型凭空编造。
- **架构与合规确认是否已过期？** 每一次人工确认都会记录底层文件的 **SHA-256 水印**——一旦相关源码发生变更，确认状态立即自动降级为 `INFERRED`（待重新确认）。

## 30 秒快速开始

### 1. 直接交给你的 AI 编程助手（Claude Code / Cursor / Codex / Windsurf）

在任意代码仓库中粘贴这句话：

> Use https://github.com/New1Direction/OntologyEX to give me an overview of this repository and the business behind it.

Agent 只读扫描仓库（不执行项目代码、不安装项目依赖），并生成**单文件离线交互页面**，清晰呈现目标用户、资金流向、核心用户旅程、潜在故障点与未决问题。

### 2. 两行命令启动本地控制室（Control Room）或安装多端技能

需要 Python 3.11+：

```bash
uv tool install git+https://github.com/New1Direction/OntologyEX.git
ontologyex up --repo /path/to/your/repo
```

一键将技能安装到项目（支持 **Claude Code、Cursor、Codex、Gemini CLI、Windsurf**）：

```bash
ontologyex install --project /path/to/your/repo --hosts all
```

控制室仅监听本地 `127.0.0.1`：
- **`/business` & `/twin`**：查看业务动作依赖的服务与外部供应商，模拟单点故障级联影响。
- **`/command` & `/digest`**：按证据优先级排序待处理风险，并生成每周架构与策略漂移摘要。
- **`/compliance` & `/owners`**：将 SOC 2、PCI DSS、HIPAA、GDPR 控制项映射到具体源码行，对比 `CODEOWNERS` 与 Git 历史归属空白。
- **`/impact`**：精确到路由处理函数（Handler）与跨文件符号的变更爆炸半径分析。

### 3. 通过 MCP 让 AI Agent 共享同一套模型（19 个工具 + 策略护栏）

```bash
ontologyex mcp --control-room http://127.0.0.1:8765 --agent claude --operator "Your Name"
```

默认只读（16 个证据检索、变更影响、合规与漂移工具 + 3 个需人工审批的提案工具），每次调用均写入审计日志，且所有响应强制携带 `execution_authorized: false`。

### 4. GitHub Action：在每个 Pull Request 自动生成业务与合规影响报告

```yaml
- uses: New1Direction/OntologyEX@main
  with:
    base-ref: origin/main
    head-ref: HEAD
```

## 五重验证体系（CI 每次提交强制校验）

| 验证层 | 校验内容 |
|---|---|
| **Golden 基准快照** | 覆盖电商、诊所与演示系统的 19 组固定 Git 历史输出，任何未声明原因的 JSON 路径变动直接阻断 CI。 |
| **Rust ≡ Python 差分一致性** | 对比仓库发现、实时 OTLP 遥测接收（Rust 达 **231 万 spans/s**）、实体上下文与 3,000 组随机决策批次。 |
| **Lean 4 形式化定理** | **122 条定理**覆盖健康聚合、证据等级阶梯（G0–G4）、决策队列、SHA-256 水印降级与过期视图拒绝，逐行对齐 Python 输出。 |
| **Bend 业务法则证明** | 使用 Bend 证明器独立验证核心业务状态聚合与决策不变式。 |
| **Rattle + AnTT 双内核与对抗门禁** | 通过 AnTT `judge` + Aeneas/Lean 验证的 `proved` 双内核（零公理、3,976 项内核对象）、`rattle-gate` 五门变异对抗测试及 **1,781 行正规形一致性表**（[`proofs/rattle/`](../../proofs/rattle/README.md)）。 |

## 开源协议

[MIT](../../LICENSE) © 2026 New1Direction
