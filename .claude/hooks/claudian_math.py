"""UserPromptSubmit hook：只在 Claudian 里生效，提醒模型用 ask skill 回答数学提问并记入问题本。

判断 Claudian 的依据：Claudian 通过 Agent SDK 启动 Claude Code，环境变量 CLAUDE_CODE_ENTRYPOINT 为 "sdk-ts"；
Claude 桌面应用是 "claude-desktop"，命令行是 "cli"，这两种情况下本脚本什么都不输出。
用户消息以 "/" 开头（显式调用 skill 或命令）时也不输出。
规则本身写在 CLAUDE.md 第 11 节，这里只做提醒。
"""
import json
import os
import sys

REMINDER = (
    "（知识库自动提醒，用户看不到这段）先判断用户这条消息是不是数学问题："
    "问概念或定义、问定理为什么成立、请讲解证明、题目没思路或问“这道题怎么做”、检查证明或计算、请求举例或反例，都算数学问题。"
    "是数学问题：调用 ask skill，直接回答，并在 _问题本/ 新建或更新记录页（注明关联条目）；少调工具，不必向用户说明。"
    "不是数学问题（找文件或条目、索引、同步、插件、格式、导入导出等知识库操作，或闲聊）：正常回答，不记入问题本。规则见 CLAUDE.md 第 11 节。"
)


def main():
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT") != "sdk-ts":
        return
    try:
        data = json.load(sys.stdin)
    except Exception:
        data = {}
    prompt = str(data.get("prompt", "")).lstrip()
    if prompt.startswith("/"):
        return
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                             "additionalContext": REMINDER}}, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
