# Agent 框架范式：从最小循环到四范式

> **这份文档解决什么**：把"agent 有哪些范式"从一张名词表，变成一条可操作的推论链——为什么同一个 30 行循环能长出 ReAct / Reflexion / Plan-Execute / Multi-Agent 四种风格，哪些改动是插件、哪些才是真重构。
> **标注约定**：`[事实]` 公开论文/文档；`[推断]` 基于公开逆向或行为反推，非官方说明；`[经验]` 工程实践结论，有边界。
> **配套代码**：`agent_paradigms_demo.py`（本仓库），四个范式共用一个 `run()`，`--mock` 模式无 key 可跑。
> **建立日期**：2026-12-01

---

## 0. 一分钟地图

```
Agent = 循环 + 工具 + 上下文管理 + 权限/沙箱 + 终止判断

                    留 5 个接缝 ↓ 范式只是插件
ReAct（裸循环）
 ├─ Reflexion     = run() 外面套「重试 + 文字批评记忆」
 ├─ Plan-Execute  = 循环外的计划对象 / 循环内的 todo 工具
 └─ Multi-Agent   = 同一个 run() 调多次，只换 system prompt

真要重构的不是范式，是非功能需求：
可重入 · 事件流 · 可序列化 · 权限统一入口 · token 打点
```

一句话：**范式决定"谁决定下一步"，不决定"代码长什么样"。**

---

## 1. 五分钟复习版

1. **范式不是架构，是控制策略**：区别只在"谁决定下一步、消息历史里放什么"。
2. **最小 agent 只有 30 行**，四个范式都是它在不同接线下的形态。
3. **留 5 个接缝**（可重入 / 消息做参数 / 工具可注入 / 事件流 / 终止策略），换范式不用动核心。
4. **生产里 Plan-Execute 和 Multi-Agent 通常塞回 ReAct 当工具**（TodoWrite、Task），因为计划一旦是"控制流"就失去适应性。
5. **Claude Code 的强是反框架的**：没 LangChain、没向量库、没编排图，力气全花在上下文、工具语义、权限上 `[推断·公开逆向]`。
6. **判断段位看 8 个问题**，答不出"压缩 / 权限 / eval"的基本是 demo 级。
7. **面试别说"我用了 ReAct 框架"**，说"ReAct 循环 + 哪几个工程增强"。

---

## 2. 先破除幻觉：Agent 只有五件事

市面上的"架构"被讲得很玄。剥掉营销，一个 agent 系统就是五个组件的组合，每个组件都有一种典型死法：

| 组件 | 做什么 | 做砸了会怎样 |
|---|---|---|
| **循环** | 调模型 → 解析工具调用 → 执行 → 结果回填 → 再调 | 死循环、提前终止、步数失控 |
| **工具** | 与外界交互（读写文件、执行命令、查 API） | 工具太粗模型不会用；返回太脏上下文爆炸 |
| **上下文管理** | 压缩、隔离、记忆、检索 | 20 步后失忆、跑偏、成本翻倍 |
| **权限/沙箱** | 能做什么、在哪里做 | 删库、提示注入、无法审计 |
| **终止判断** | 何时算完、何时放弃 | 永远不停，或者一有输出就停 |

**LangChain / LangGraph / AutoGen 是在这五件事外面包了一层抽象，不是必需品** `[经验]`。它们的真实价值是"可观测、可持久化、生态连接器"，不是"让 agent 能思考"。

判断一个框架时问自己：**我是在用它解决那五件事里的哪一件，还是只是想少写点胶水？**

---

## 3. Claude Code 的架构：一个反框架样本

> 来源：官方文档（工具列表、CLAUDE.md、hooks、权限模式、subagents）+ 对 npm 包 `cli.js` 的公开逆向分析。**不是官方架构文档**，细节以工程直觉还原，标注 `[推断]`。

| 部分 | 实际做法 | 性质 |
|---|---|---|
| 主循环 | 一个流式 while：模型输出里夹工具调用，执行完作为 tool 结果回填 | `[推断]` 公开逆向 |
| 工具层 | 十几个手写工具：Bash / Read / Write / Edit / Glob / Grep / Task / TodoWrite / WebFetch / MCP 工具 | `[事实]` |
| 子 agent | `Task` 工具启动**全新上下文窗口**跑子任务，只返回总结 | `[事实]` subagents |
| 上下文 | CLAUDE.md 层级记忆 + 接近上限自动 `/compact` 压缩 + 大量 prompt caching | `[事实]` + `[推断]` |
| 代码检索 | **没有向量库、没有 RAG**，靠 grep/glob + 模型自己 ls 和读文件 | `[推断]` |
| 权限 | 按工具 + 参数模式做 allow/deny，plan 模式只读，hooks 卡点 | `[事实]` |
| 编排 | **没有多 agent 编排图**，没有 planner/executor/reviewer 三段式 | `[推断]` |

**结论**：一个被普遍认为"nb"的产品，在架构上恰恰是**反框架**的。它把工程力气全花在：

- 工具返回的信息密度（带行号、带 diff、带可自愈的报错）
- 上下文在 20 万 token、连续 200 步下的稳定性
- 权限模型细到命令级/路径级

**为什么反框架能赢**：agent 的瓶颈从来不是"编排表达能力不够"，而是"长上下文 + 长步数下的稳定性"。编排图解决的是前者，而前者早就够用了。

> 这一点在面试里很好用：被问"为什么不用 LangGraph"，答"图适合固定流程，agent 的路径是动态的；图真正提供的是持久化和可观测，这两件事可以单独做，不必把控制流也交给图"。

---

## 4. 最小 Agent：30 行 + 5 个接缝

### 4.1 核心循环

```python
def run(task, llm, tools, policy, emit):
    messages = [{"role": "system", "content": SYS},
                {"role": "user",   "content": task}]
    for step in range(policy.max_steps):
        msg = llm(messages, tools)                 # S3
        messages.append(msg)
        emit("assistant", msg)                     # S4
        if not msg.get("tool_calls"):
            return Result(answer=msg["content"], messages=messages)  # S5
        for call in msg["tool_calls"]:
            out = safe_exec(tools[call["name"]], call["args"])
            messages.append(tool_msg(call, out))
        if policy.stalled(messages):               # S5
            return Result(answer="[无进展，终止]", messages=messages)
```

看起来平平无奇，但**换范式要不要重构，全看这里的参数化程度**。

### 4.2 五个接缝

| 接缝 | 具体做法 | 不留会怎样 |
|---|---|---|
| **S1 可重入** | `run()` 无全局状态，可被自己调用 | 想做子 agent / 并行要重写 |
| **S2 消息为参数** | history 传入传出，不藏在闭包里 | 做不了反思重试、分支、回放 |
| **S3 工具可注入** | `tools` 是字典，不是一个全局注册表 | 角色差异化、单测 mock 都做不了 |
| **S4 事件流** | 每步 `emit(event)` | UI 流式、日志、成本核算、eval 全部事后补 |
| **S5 终止策略** | 步数/token/无进展/外部信号，做成策略对象 | 只能硬编码 `for i in range(20)` |

**这五个接缝是本文最重要的一张表。** 范式可以随时加，接缝事后补会很痛。

---

## 5. 四范式：同一循环的四种接线

> 论文出处：ReAct `[Yao et al., ICLR 2023]`；Reflexion `[Shinn et al., NeurIPS 2023]`；Plan-and-Solve `[Wang et al., ACL 2023]`。

### 5.1 ReAct（裸循环）

**机制**：Thought → Action → Observation → 再 Thought，模型自己决定每一步。

```
模型 ──tool_call──▶ 执行器 ──observation──▶ 模型 ──tool_call──▶ ... ──final──▶ 结束
```

**代码**：就是上面那个 `run()`，一个字都不用加。

**强在哪**：
- 路径完全动态，遇到意外能改路线
- 不需要预先知道任务有几步
- 实现最短，调试最直观

**死在哪**：
- 上下文线性累积，步数一多就爆
- 容易陷入"局部最优"：反复读同一个文件、改同一个小错
- 不擅长需要全局规划的长任务（比如"重构整个模块"）

**常用补丁**：无进展检测、重复调用折叠、每 N 步强制总结。

### 5.2 Reflexion（反思重试）

**机制**：跑完一轮 → 批评者评估 → 把"文字教训"写进下一轮的上下文 → 重跑。**不训练模型，只改上下文。**

```
attempt 1 ──▶ 结果 ──▶ critic ──反馈文字──┐
                                          ▼
attempt 2（task + 反馈）──▶ 结果 ──▶ critic ──▶ 成功/放弃
```

**代码**（相对 `run()` 零改动）：

```python
def reflexion(task, llm_factory, tools, k=3):
    memory = []
    for attempt in range(1, k + 1):
        ctx = task + ("\n\n上一轮的问题：\n" + "\n".join(memory) if memory else "")
        r = run(ctx, llm_factory(attempt), tools, policy, emit)
        ok, feedback = critic(task, r.answer)   # 也可以是单测/编译/lint
        if ok:
            return r
        memory.append(feedback)
    return r
```

**最关键的一点：critic 的信号从哪来。** 优先级从高到低：

1. **可执行验证**：单测、编译、类型检查、运行结果断言 —— 最可靠
2. **规则校验**：格式、必填字段、引用是否存在
3. **模型自评** —— 最不可靠，没有外部信号时容易"自我感觉良好"

**强在哪**：对"有明确成功判定"的任务（修 bug、过测试、过 schema）提升明显 `[事实·论文]`。

**死在哪**：
- 没有外部信号时，critic 和 actor 共享同一套幻觉，越反思越自信
- 成本 × k，延迟 × k

### 5.3 Plan-Execute（先规划再执行）

**机制**：planner 先产出步骤表，executor 逐步执行；失败则 re-plan。

```python
def plan_execute(task, planner, executor_factory, tools):
    plan = planner(task)                     # ["定位配置文件", "读取端口定义", "给出修改"]
    results = []
    for step in plan:
        r = run(step, executor_factory(), tools, policy, emit)   # 复用同一个 run
        if r.failed:
            plan = replan(task, plan, results, r)                # 失败才重规划
        results.append(r)
    return merge(results)
```

**强在哪**：
- 可以**把计划给人看**（审批、纠偏），这是 to B 场景的刚需
- 每步上下文独立，长任务成本更可控
- 步骤表本身就是进度展示和断点续跑的单位

**死在哪**：
- 计划一旦错了，执行得越顺偏差越大
- 预规划假设了"执行前就知道要做什么"，而多数探索型任务是反过来的
- re-plan 触发条件不好定：太敏感会抖动，太迟钝会白跑

### 5.4 Multi-Agent（多角色）

**机制**：同一个 `run()` 调多次，每次换 system prompt / 工具集，结果互相传递。

三种常见拓扑：

```
manager-worker        pipeline              debate
    manager          A → B → C            A ⇄ B
   ↙      ↘          (串行交接)           ↘ ↙
  W1      W2                              judge
```

**代码**（注意：**多 agent 只是给自己加了一个工具**）：

```python
def make_delegate(workers, tools, policy, emit):
    def delegate(role: str, task: str) -> str:
        r = run(task, workers[role].llm, workers[role].tools or tools,
                policy, emit)
        return r.answer                      # 只把结论回传，上下文不带回
    return delegate

# 主 agent 就是普通 run，工具表里多一个 delegate
run(task, llm, {**tools, "delegate": make_delegate(...)}, policy, emit)
```

**强在哪**：
- **上下文隔离**：子任务在自己的窗口里烧 token，主线程只收结论 —— 这是它最大的真实价值
- 角色分工可以配不同工具集（搜索 agent 只读、写代码 agent 可写）
- 天然支持并行

**死在哪**：
- 通信有损：子 agent 的中间发现传不回来，主 agent 会重复劳动
- 错误会放大：A 编一个事实，B 当真，C 基于它下结论
- 调试地狱：一次任务 6 个上下文窗口，复现问题极难
- 成本经常是 3–10 倍，收益却不稳定

**判断标准**：只有当"**上下文隔离带来的收益 > 通信损失 + 成本**"时才上多 agent。典型正例是"检索（大量脏上下文）→ 写作（需要干净上下文）"；反例是"一个 5 步的小重构"。

### 5.5 四范式对照表

| 维度 | ReAct | Reflexion | Plan-Execute | Multi-Agent |
|---|---|---|---|---|
| 谁决定下一步 | 模型逐步 | 模型 + 批评者 | 规划器 | 各角色自己 |
| 上下文增长 | 线性累积 | 每轮重置 + 记忆 | 每步独立 | 每次委派独立 |
| 失败恢复 | 自查自纠 | 显式重试 | 重规划 | 角色互审 |
| 前提条件 | 无 | **有可验证信号** | **步骤可预知** | **任务可切分** |
| 典型成本 | 1× | k× | 1× + 规划开销 | 角色数× |
| 主要死法 | 长任务跑偏 | 无信号时自我幻觉 | 计划僵化 | 通信爆炸 |
| 代表场景 | 日常编码、查资料 | 修 bug、过测试 | 迁移、批量改造 | 研究、长文写作 |

### 5.6 选择决策树

```
任务有可验证的成功判定吗？
├─ 有 ──▶ 结果不稳定？ ──是──▶ Reflexion（套在 ReAct 外面）
│                        └─否──▶ ReAct
└─ 无 ──▶ 执行前能说清步骤吗？
          ├─ 能，且需要人审 ──▶ Plan-Execute
          └─ 不能 ──▶ 需要隔离脏上下文吗？
                      ├─ 需要 ──▶ 主 ReAct + 子 agent（Task 工具）
                      └─ 不需要 ─▶ 裸 ReAct，别加戏
```

**默认答案永远是裸 ReAct**，其他三种是"遇到具体病症"才吃的药。

---

## 6. 反直觉：生产里范式被塞回 ReAct

前面说范式是插件，但真实产品更进一步：**Plan 和 Multi-Agent 被降级成 ReAct 内部的一个工具。**

| 范式 | 在 ReAct 内的形态 | 谁这么做 |
|---|---|---|
| Plan-Execute | `todo_write(todos)` 工具：模型自己写计划、自己勾选、自己改计划 | Claude Code 的 TodoWrite `[事实]` |
| Multi-Agent | `task(description)` 工具：背后是另一次 `run()` | Claude Code 的 subagents `[事实]` |
| Reflexion | 压缩时的自检摘要 + 失败后重试 | `/compact` 的行为近似 `[推断]` |

**为什么？** 因为**计划一旦成为控制流，就失去了适应性**。

- 外层计划器：plan 错了，executor 只能硬着头皮走，或者整段重来
- 内层 todo 工具：plan 就是消息历史里的一个可变状态，模型随时能改、能加、能删

这不是"降级"，是**把计划从控制流降为状态**。代价是模型要自己维护计划（依赖强模型），收益是永不僵化。

> 面试加分点：能说清"为什么 Claude Code 用 TodoWrite 而不是 planner-executor 架构"，基本就跨过了"背名词"这一层。

---

## 7. 什么才真的需要从根上重构

不是范式，是下面这些**非功能需求**。它们必须在写第一行时留好接缝，事后补的代价远大于范式：

| 需求 | 必须的前置设计 | 事后补的代价 |
|---|---|---|
| 子 agent / 并行 | `run()` 可重入、无全局状态、结果可序列化 | 全局 registry 全拆 |
| UI 流式 / 可观测 | 事件流从第一天就有 | 到处加 print，再抽象成事件 |
| 断点续跑 | 消息可序列化、工具调用有幂等 ID | 历史里塞了不可序列化对象，重写 |
| 权限 / 沙箱 | 工具执行走统一入口 `safe_exec` | 工具散落各处，逐个加校验 |
| 成本核算 | 每次 LLM 调用打点 token | 账单对不上，无法定位是谁烧的 |
| eval | agent 可当纯函数 `f(task) -> result` 调用 | 无法回归，只能靠 demo 手感 |

**判断标准**：如果某个改动会让 `f(task) -> result` 这个函数签名变形，那就是重构；如果只是换接线，那就是插件。

---

## 8. 段位判断：8 问 + 断代点清单

### 8.1 拿到任何 agent 产品，按顺序问 8 个问题

1. 主循环长什么样？退出条件是什么？
2. 有几个工具？每个的输入输出是否"信息密集"（带行号/带 diff/带可自愈报错）？
3. 上下文超了怎么办？截断、摘要、子 agent 隔离，还是外置成文件？
4. 记忆存在哪？进程内存、文件、还是数据库？
5. 权限怎么判？有没有只读模式、沙箱、命令级确认？
6. 失败怎么处理？重试、回退、换策略，还是直接报错？
7. 一次典型任务的步数、token、成本、P50 延迟是多少？
8. 有没有 eval 集？指标是什么？改了 prompt 怎么证明没退化？

**答不出 3、5、8 的，基本是 demo 级。**

### 8.2 断代点清单（中一条就落后一代）

- [ ] 一次性生成或固定两三轮，不是开放循环
- [ ] 上下文只做截断，没有压缩、没有隔离
- [ ] 检索靠向量库 top-k 拼 prompt，代码/文档都这么干
- [ ] 工具大而全（一个 `execute_task`），或者只有 search + answer
- [ ] 没有权限分级、没有沙箱、没有失败自愈
- [ ] prompt 是一大坨 system message，没有分层、没有缓存
- [ ] 没有 eval，改一版看 demo 觉得"好像好点了"

> 这些**不是范式不同**，是同一个范式里工程成熟度差了一代。所以"落后但没断代"这个直觉是准确的：还是个 ReAct，只是裸奔版。

---

## 9. 为什么 Qoder / Claude Code 这类产品"看着 nb"

把神秘感拆掉，来源基本不超出第四节那五项：

| 体感来源 | 背后的机制 | 性质 |
|---|---|---|
| "它好像懂整个仓库" | 预索引成仓库 wiki / 模块文档，省掉探索步数 | `[推断]` |
| "它能干一小时的活" | 长任务模式：先出规格/计划，再执行，失败重规划 | `[推断]` |
| "它知道我为什么这么改" | 工具返回可解释：读了哪些文件、依据是什么 | `[推断]` |
| "它反应快" | 模型强 + prompt 缓存 + 并行 + 流式 | `[经验]` |
| "它不乱来" | 权限分级 + 只读模式 + 可回滚 | `[经验]` |

（Qoder 的公开能力包括 Repo Wiki、Quest 长任务模式 `[事实·公开宣传]`；内部实现为 `[推断]`。）

**没有一条需要"新范式"。** 它们赢在把老范式做到了产品级：上下文工程 + 工具语义 + 延迟成本。

---

## 10. 面试双用

### 10.1 30 秒口述版

> "Agent 的骨架只有一个循环：模型输出工具调用，框架执行，把结果回填，直到模型不再调工具。ReAct 就是这个裸循环；Reflexion 是在外层套重试和文字批评；Plan-Execute 是把计划变成循环里的状态（比如 todo 工具）或者外层步骤表；Multi-Agent 是把同一个 `run()` 调多次、换 system prompt，本质上只是给自己加了一个 `delegate` 工具。所以范式之间是接线方式的差别，不是重写架构。真正难的是上下文管理、权限和 eval。"

### 10.2 常见追问

| 追问 | 回答要点 |
|---|---|
| ReAct 和 CoT 区别？ | CoT 只在脑内推理；ReAct 推理与行动交替，用环境反馈纠错 |
| 为什么不用 LangGraph？ | 图适合固定流程；agent 路径动态。图真正给的是持久化和可观测，可单独实现 |
| 什么时候上多 agent？ | 上下文隔离收益 > 通信损失 + 成本时；反例是一个 5 步小重构 |
| 怎么防死循环？ | 三重：步数上限、无进展检测（同工具同参数重复）、显式终止调用 |
| 上下文爆了怎么办？ | 四级：摘要压缩 → 子 agent 隔离 → 外置文件记忆 → 按需检索，按代价排序 |
| 怎么证明改好了？ | eval 集 + 三个指标：通过率、token、步数；没有 eval 就是靠手感 |
| 范式选型的依据？ | 先看任务有没有可验证信号，再看步骤能否预知，最后看上下文能否切分 |

### 10.3 反问（显得你真的做过）

- 现在一次任务的 P50 步数和 token 是多少？成本怎么核算的？
- 有没有 eval 集？改 prompt 之后靠什么判定没有退化？
- 上下文超限是截断、压缩还是子 agent 隔离？压缩时丢的是哪部分？

---

## 11. 附录 A：配套 demo

`agent_paradigms_demo.py` —— 四个范式**共用一个 `run()`**，只改接线：

```bash
python agent_paradigms_demo.py --mode react        # 裸循环
python agent_paradigms_demo.py --mode reflexion    # 失败重试 + 批评记忆
python agent_paradigms_demo.py --mode plan         # 外层计划 + 复用 run
python agent_paradigms_demo.py --mode multi        # delegate 工具调多次 run
```

默认 `--mock`：用脚本化假模型 + 假文件系统，**无需 API key**，只为展示循环结构与上下文流向。
加 `--real` 则走任意 OpenAI 兼容接口（环境变量 `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL`）。

看 demo 时只需盯三件事：

1. 四个 `run()` 调用之间**有没有重复代码**（答案：没有）
2. `delegate` 是不是只是一个普通工具（答案：是）
3. 加了批评记忆之后，第二轮 messages 里多了什么（答案：多了一段文字）

---

## 12. 附录 B：术语速查

| 术语 | 一句话 |
|---|---|
| Agent | 能循环调用工具、朝目标推进的 LLM 程序 |
| ReAct | Reason + Act 交替：想一步、做一步、看结果 |
| CoT | 只推理不行动，输出思考链 |
| Reflexion | 失败后写"文字教训"再重试，不更新权重 |
| Plan-and-Execute | 先出计划再执行，失败重规划 |
| ToT | 把推理做成树搜索，多分支评估回溯（成本高） |
| Context Engineering | 决定每一步把哪些内容放进窗口，以及放不下时怎么办 |
| Compaction | 接近窗口上限时，把历史摘要压缩 |
| Subagent | 独立上下文窗口的子任务进程，只回传结论 |
| Tool Use / Function Calling | 模型输出结构化调用，框架负责执行 |
| Eval | 固定任务集 + 指标，用来判定改动是提升还是退化 |

---

## 13. 参考与边界

**论文**
- ReAct: Synergizing Reasoning and Acting in Language Models — Yao et al., ICLR 2023
- Reflexion: Language Agents with Verbal Reinforcement Learning — Shinn et al., NeurIPS 2023
- Plan-and-Solve Prompting — Wang et al., ACL 2023
- Chain-of-Thought Prompting — Wei et al., NeurIPS 2022
- Tree of Thoughts — Yao et al., NeurIPS 2023

**本文的边界**
- Claude Code 的内部结构来自公开逆向推断，官方从未发布架构说明；工具列表、subagents、hooks、权限模式、CLAUDE.md 为官方文档事实。
- 四范式的"成本倍数"是量级估计，不是基准测试结果。
- "范式塞回 ReAct"是工程观察，不是唯一正确答案；强监管场景（金融 SOP、医疗流程）里外层 Plan-Execute 仍然更合适，因为**僵化在那里是特性不是缺陷**。
