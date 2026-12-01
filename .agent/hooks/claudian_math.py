"""agy 的 PreInvocation hook：只在 Claudian 里生效，提醒模型用 ask skill 回答数学提问并记入问题本。

这是 .claude/hooks/claudian_math.py（Claude Code 的 UserPromptSubmit hook）的 agy 版，提醒文字相同。

判断 Claudian 的依据：Claudian 通过 `agy acp`（ACP 服务）启动 agy，命令行直接运行 agy 时进程链里没有 acp。
PreInvocation 在一轮里每次调用模型前都会触发，只在 invocationNum 为 0（用户刚发消息、第一次调用模型）时提醒，
提醒以系统消息注入，会留在对话里，所以一轮提醒一次就够了。
用户消息以 "/" 开头（显式调用 skill 或命令）时不提醒。
测试时可设环境变量 AGY_MATH_HOOK_FORCE=1，跳过 Claudian 判断。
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


def _is_agy_acp_argv(argv):
    if not argv:
        return False
    exe = os.path.basename(argv[0]).lower()
    return exe in {"agy", "agy.exe"} and "acp" in argv[1:]


def _launched_by_acp_windows():
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    class PROCESS_BASIC_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("Reserved1", ctypes.c_void_p),
            ("PebBaseAddress", ctypes.c_void_p),
            ("Reserved2", ctypes.c_void_p * 2),
            ("UniqueProcessId", ctypes.c_size_t),
            ("Reserved3", ctypes.c_void_p),
        ]

    class UNICODE_STRING(ctypes.Structure):
        _fields_ = [
            ("Length", wintypes.USHORT),
            ("MaximumLength", wintypes.USHORT),
            ("Buffer", ctypes.c_void_p),
        ]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    nt = ctypes.WinDLL("ntdll", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell32.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    k32.LocalFree.argtypes = [wintypes.HLOCAL]
    k32.LocalFree.restype = wintypes.HLOCAL

    snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)
    if snap == wintypes.HANDLE(-1).value:
        return False
    tree = {}
    try:
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(pe)
        if k32.Process32FirstW(snap, ctypes.byref(pe)):
            while True:
                tree[pe.th32ProcessID] = (pe.th32ParentProcessID, pe.szExeFile)
                if not k32.Process32NextW(snap, ctypes.byref(pe)):
                    break
    finally:
        k32.CloseHandle(snap)

    def read_cmdline(pid):
        h = k32.OpenProcess(0x0400 | 0x0010, False, pid)
        if not h:
            return None
        try:
            pbi = PROCESS_BASIC_INFORMATION()
            ret = wintypes.ULONG()
            if nt.NtQueryInformationProcess(h, 0, ctypes.byref(pbi), ctypes.sizeof(pbi), ctypes.byref(ret)) != 0:
                return None
            ptr_size = ctypes.sizeof(ctypes.c_void_p)
            pp_off = 0x20 if ptr_size == 8 else 0x10
            cmd_off = 0x70 if ptr_size == 8 else 0x40
            pp = ctypes.c_void_p()
            read = ctypes.c_size_t()
            if not k32.ReadProcessMemory(h, ctypes.c_void_p(pbi.PebBaseAddress + pp_off), ctypes.byref(pp), ptr_size, ctypes.byref(read)):
                return None
            us = UNICODE_STRING()
            if not k32.ReadProcessMemory(h, ctypes.c_void_p(pp.value + cmd_off), ctypes.byref(us), ctypes.sizeof(us), ctypes.byref(read)):
                return None
            if not us.Length or not us.Buffer:
                return ""
            buf = ctypes.create_unicode_buffer(us.Length // 2 + 1)
            if not k32.ReadProcessMemory(h, ctypes.c_void_p(us.Buffer), buf, us.Length, ctypes.byref(read)):
                return None
            return buf.value
        finally:
            k32.CloseHandle(h)

    def split_cmdline(cmd):
        argc = ctypes.c_int()
        argv_p = shell32.CommandLineToArgvW(cmd, ctypes.byref(argc))
        if not argv_p:
            return []
        try:
            return [argv_p[i] for i in range(argc.value)]
        finally:
            k32.LocalFree(argv_p)

    pid = os.getppid()
    for _ in range(8):
        if pid not in tree:
            return False
        ppid, exe_name = tree[pid]
        if exe_name.lower() in {"agy", "agy.exe"}:
            cmd = read_cmdline(pid)
            if cmd and _is_agy_acp_argv(split_cmdline(cmd)):
                return True
        if not ppid or ppid == pid:
            return False
        pid = ppid
    return False


def launched_by_acp():
    """沿父进程往上找，命令行里出现 `agy acp`（含 Windows 的 `agy.exe acp`）就算 Claudian。"""
    if sys.platform == "win32":
        try:
            return _launched_by_acp_windows()
        except Exception:
            return False
    pid = os.getppid()
    for _ in range(8):
        try:
            args = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")
            names = [a.decode("utf-8", "replace") for a in args if a]
            if _is_agy_acp_argv(names):
                return True
            pid = int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return False
        if pid <= 1:
            return False
    return False


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    if str(data.get("invocationNum", "0")) != "0":
        return
    if str(data.get("lastUserInput", "")).lstrip().startswith("/"):
        return
    if os.environ.get("AGY_MATH_HOOK_FORCE") != "1" and not launched_by_acp():
        return
    print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": REMINDER}}]}, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
