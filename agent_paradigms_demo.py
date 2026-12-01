#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
agent_paradigms_demo.py

四个 agent 范式共用同一个 run() 循环，只改接线：
    react     裸循环（模型自己决定每一步）
    reflexion 外层重试 + 文字批评记忆
    plan      外层计划 + 每步复用 run()
    multi     delegate 只是一个工具，背后是另一次 run()

默认 mock 模式：脚本化假模型 + 假文件系统，无需 API key。
    python agent_paradigms_demo.py --mode react

真实模式（任意 OpenAI 兼容接口）：
    set OPENAI_API_KEY=...
    set OPENAI_BASE_URL=https://api.openai.com/v1
    set OPENAI_MODEL=gpt-4o-mini
    python agent_paradigms_demo.py --mode react --real

看这个 demo 时只需盯三件事：
    1. 四个 run() 调用之间有没有重复代码        -> 没有
    2. delegate 是不是只是一个普通工具          -> 是
    3. 加了批评记忆后第二轮 messages 多了什么   -> 一段文字
"""

import argparse
import json
import os
import sys
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------- 假世界

FS = {
    ".": "app.py\nconfig.ini\nREADME.md",
    "config.ini": "[server]\nhost = 0.0.0.0\nport = 8080\n",
    "app.py": (
        "from config import load\n"
        "\n"
        "cfg = load('config.ini')\n"
        "print('listen on', cfg['port'])\n"
    ),
    "README.md": "# demo\n\n启动: python app.py\n",
}

TASK = "服务启动后监听在 8080，但部署环境要求 8000。找出配置在哪，并给出修改。"

DEFAULT_SYSTEM = "你是一个会使用工具的编码 agent。先看目录，再读文件，最后给出结论。"


def t_list_dir(path="."):
    if path not in FS and path != ".":
        return "ERROR: 目录不存在: %s" % path
    return FS["."]


def t_read_file(path):
    if path not in FS:
        return "ERROR: 文件不存在: %s" % path
    lines = FS[path].splitlines()
    return "\n".join("%3d| %s" % (i + 1, line) for i, line in enumerate(lines))


TOOLS = {"list_dir": t_list_dir, "read_file": t_read_file}

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "列出目录下的文件",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "按行号读取文件内容",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
]

# ---------------------------------------------------------------- 工具调用与循环

_seq = [0]


def tool_call(name, args):
    _seq[0] += 1
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": "call_%d" % _seq[0], "name": name, "args": args}],
    }


def final(text):
    return {"role": "assistant", "content": text}


def safe_exec(tools, call):
    """接缝：所有工具执行走同一个入口，权限/审计/超时都挂在这里。"""
    fn = tools.get(call["name"])
    if fn is None:
        return "ERROR: 未知工具 %s" % call["name"]
    try:
        return str(fn(**call["args"]))
    except Exception as exc:  # 让模型能自己看到错误并纠正
        return "ERROR: %s: %s" % (type(exc).__name__, exc)


def run(task, llm, tools, max_steps=6, emit=None, system=None):
    """
    唯一的核心循环。四个范式都调它，没有第二个循环实现。

    接缝：
      S1 可重入      —— 无全局状态，可以被自己调用（delegate）
      S2 消息为参数  —— messages 在函数内构造并随结果返回
      S3 工具可注入  —— tools 是参数
      S4 事件流      —— emit 是参数
      S5 终止策略    —— 无 tool_calls 即结束；max_steps 兜底
    """
    messages = [
        {"role": "system", "content": system or DEFAULT_SYSTEM},
        {"role": "user", "content": task},
    ]
    for step in range(1, max_steps + 1):
        msg = llm(messages, tools)
        messages.append(msg)
        if emit:
            emit(step, "assistant", msg)
        if not msg.get("tool_calls"):
            return {"answer": msg.get("content") or "", "messages": messages, "steps": step}
        for call in msg["tool_calls"]:
            out = safe_exec(tools, call)
            messages.append(
                {"role": "tool", "tool_call_id": call["id"], "name": call["name"], "content": out}
            )
            if emit:
                emit(step, "tool", {"name": call["name"], "args": call["args"], "content": out})
    return {"answer": "[超过步数上限，强制终止]", "messages": messages, "steps": max_steps}


# ---------------------------------------------------------------- 假模型

class MockLLM:
    """脚本化假模型：根据已经看到几条观测决定下一步，模拟一个正常的探索顺序。"""

    def __init__(self, quality="good", label="mock"):
        self.quality = quality
        self.label = label

    def __call__(self, messages, tools):
        obs = [m for m in messages if m["role"] == "tool"]
        if not obs:
            return tool_call("list_dir", {"path": "."})
        if len(obs) == 1 and "config.ini" in obs[-1]["content"]:
            return tool_call("read_file", {"path": "config.ini"})
        if self.quality == "bad":
            return final("端口配置看起来正常（8080），未发现问题。")
        return final(
            "问题在 config.ini 第 3 行：`port = 8080`，部署要求 8000。\n"
            "修改：把 8080 改为 8000。"
        )


class ManagerLLM:
    """主 agent：两次 delegate，一次汇总。它不知道子 agent 内部做过什么。"""

    def __call__(self, messages, tools):
        obs = [m for m in messages if m["role"] == "tool"]
        if not obs:
            return tool_call("delegate", {"role": "researcher", "task": TASK})
        if len(obs) == 1:
            return tool_call(
                "delegate",
                {"role": "reviewer", "task": "请审查并复核这个结论：" + obs[0]["content"]},
            )
        return final("结论（研究者 + 审查者交叉确认）：\n" + obs[-1]["content"])


def critic(task, answer):
    """批评者。真实系统里优先级：单测/编译 > 规则校验 > 模型自评。"""
    ok = ("8000" in answer) and ("8080" in answer) and ("config.ini" in answer)
    if ok:
        return True, ""
    return False, (
        "- 没有指出具体文件与行号\n"
        "- 没有给出修改前后的取值\n"
        "- 只读了一个文件就下结论"
    )


# ---------------------------------------------------------------- 打印

def console_emit(prefix="  "):
    def _emit(step, kind, payload):
        if kind == "tool":
            body = payload["content"].replace("\n", "\n" + prefix + "      ")
            print("%s[%d] %s(%s)\n%s      <- %s" % (
                prefix, step, payload["name"], payload["args"], prefix, body))
        else:
            if payload.get("tool_calls"):
                names = ", ".join(c["name"] for c in payload["tool_calls"])
                print("%s[%d] 模型决定调用: %s" % (prefix, step, names))
            else:
                print("%s[%d] 模型给出最终答案" % (prefix, step))
    return _emit


def show_result(tag, r):
    print("\n%s: %s" % (tag, r["answer"]))
    print("    (步数 %d, 上下文消息 %d 条)" % (r["steps"], len(r["messages"])))


# ---------------------------------------------------------------- 四个范式

def mode_react(tools, factory):
    print("=== ReAct：一个裸循环，模型自己决定每一步 ===")
    r = run(TASK, factory(), tools, emit=console_emit())
    show_result("最终答案", r)


def mode_reflexion(tools, factory):
    print("=== Reflexion：run() 外面套重试 + 文字批评，run() 本身零改动 ===")
    memory = []
    for attempt in range(1, 4):
        task = TASK
        if memory:
            task = TASK + "\n\n上一轮的失败反馈：\n" + "\n".join(memory)
        print("\n--- 第 %d 轮（%s）---" % (attempt, "带上一轮教训" if memory else "无记忆"))
        llm = factory(quality="bad" if attempt == 1 else "good")
        r = run(task, llm, tools, emit=console_emit())
        ok, feedback = critic(TASK, r["answer"])
        print("  critic: %s" % ("通过" if ok else "不通过 —— " + feedback.replace("\n", " ")))
        if ok:
            show_result("最终答案（第 %d 轮）" % attempt, r)
            return
        memory.append(feedback)
    print("\n三轮都没通过，放弃。")


PLAN = [
    "定位项目里的配置文件",
    "读取端口定义并确认当前值",
    "给出修改建议",
]


def mode_plan(tools, factory):
    print("=== Plan-Execute：计划在外层，执行复用同一个 run() ===")
    print("planner 产出计划：")
    for i, step in enumerate(PLAN, 1):
        print("  %d. %s" % (i, step))
    results = []
    for i, step in enumerate(PLAN, 1):
        print("\n--- 步骤 %d: %s ---" % (i, step))
        r = run(step, factory(), tools, emit=console_emit())
        results.append(r["answer"])
        print("    该步上下文 %d 条消息（每步独立窗口，代价是重复劳动）" % len(r["messages"]))
    print("\n汇总：")
    for step, ans in zip(PLAN, results):
        print("  - %s\n    %s" % (step, ans.replace("\n", "\n    ")))


ROLES = {
    "researcher": "你是研究员，负责读代码、查配置，只输出事实。",
    "reviewer": "你是审查者，只挑错，必须核对文件与行号。",
}


def mode_multi(tools, factory):
    print("=== Multi-Agent：delegate 只是一个工具，背后是另一次 run() ===")

    def delegate(role, task):
        r = run(task, factory(), tools, system=ROLES.get(role, DEFAULT_SYSTEM))
        print("      [子 agent:%s] 用了 %d 步、%d 条消息（独立上下文），只回传结论"
              % (role, r["steps"], len(r["messages"])))
        return r["answer"]

    r = run(TASK, ManagerLLM(), dict(tools, delegate=delegate), emit=console_emit("  "))
    show_result("最终答案", r)


MODES = {
    "react": mode_react,
    "reflexion": mode_reflexion,
    "plan": mode_plan,
    "multi": mode_multi,
}


# ---------------------------------------------------------------- 真实模型（可选）

class RealLLM:
    """最小 OpenAI 兼容 function-calling 客户端，只用标准库。"""

    def __init__(self):
        self.base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        self.key = os.environ.get("OPENAI_API_KEY", "")
        self.model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
        if not self.key:
            raise SystemExit("--real 需要设置环境变量 OPENAI_API_KEY")

    def _post(self, payload):
        req = urllib.request.Request(
            self.base + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + self.key,
            },
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def __call__(self, messages, tools):
        payload = {
            "model": self.model,
            "messages": [self._encode(m) for m in messages],
            "tools": TOOL_SCHEMAS,
            "temperature": 0,
        }
        msg = self._post(payload)["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        if not calls:
            return final(msg.get("content") or "")
        return {
            "role": "assistant",
            "content": msg.get("content"),
            "tool_calls": [
                {
                    "id": c["id"],
                    "name": c["function"]["name"],
                    "args": json.loads(c["function"]["arguments"] or "{}"),
                }
                for c in calls
            ],
        }

    @staticmethod
    def _encode(m):
        if m["role"] == "assistant" and m.get("tool_calls"):
            return {
                "role": "assistant",
                "content": m.get("content"),
                "tool_calls": [
                    {
                        "id": c["id"],
                        "type": "function",
                        "function": {"name": c["name"], "arguments": json.dumps(c["args"])},
                    }
                    for c in m["tool_calls"]
                ],
            }
        if m["role"] == "tool":
            return {"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]}
        return {"role": m["role"], "content": m.get("content") or ""}


# ---------------------------------------------------------------- 入口

def main():
    ap = argparse.ArgumentParser(description="四个 agent 范式共用一个 run()")
    ap.add_argument("--mode", choices=list(MODES), default="react")
    ap.add_argument("--mock", action="store_true", help="脚本化假模型（默认行为，无需 key）")
    ap.add_argument("--real", action="store_true", help="调用真实 OpenAI 兼容接口")
    args = ap.parse_args()
    if args.mock and args.real:
        ap.error("--mock 与 --real 只能选一个")

    tools = dict(TOOLS)
    if args.real:
        real = RealLLM()

        def factory(**_kwargs):
            return real
    else:
        def factory(**kwargs):
            return MockLLM(**kwargs)

    print("任务：%s\n" % TASK)
    MODES[args.mode](tools, factory)
    print("\n提示：换 --mode 再跑一次，对比上下文条数和步数。")


if __name__ == "__main__":
    main()
