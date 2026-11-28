#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
双击桌面空白处 -> 显示/隐藏桌面图标

设计要点：
  * 全局低级鼠标钩子只负责「记录一次左键按下并立刻返回」——任何耗时操作
    （跨进程命中测试、发消息给 explorer）都在工作线程里做。
    否则回调超时，Windows 会静默摘掉钩子（实测踩过）。
  * 双击由自己判定（两次按下间隔 < 系统双击时间），不依赖系统合成 WM_LBUTTONDBLCLK。
  * 看门狗线程发现长时间收不到鼠标事件，就请求主线程重装钩子。
"""

import ctypes
import ctypes.wintypes as wt
import os
import queue
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(HERE, "toggle.log")
PID_PATH = os.path.join(HERE, "pid.txt")
DEBUG = os.path.exists(os.path.join(HERE, "debug.txt"))

WH_MOUSE_LL = 14
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONDBLCLK = 0x0203
HC_ACTION = 0
SM_CXDOUBLECLK = 36
SM_CYDOUBLECLK = 37
WM_APP_REINSTALL = 0x8001

WM_COMMAND = 0x0111
CMD_TOGGLE_DESKTOP_ICONS = 0x7402
LVM_HITTEST = 0x1012
SW_HIDE = 0
SW_SHOW = 5

PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
MEM_COMMIT = 0x1000
MEM_RELEASE = 0x8000
PAGE_READWRITE = 0x04


def log(msg):
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 200000:
            with open(LOG_PATH, "w", encoding="utf-8"):
                pass
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(time.strftime("%m-%d %H:%M:%S") + "  " + msg + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------- Win32
u = ctypes.WinDLL("user32", use_last_error=True)
k = ctypes.WinDLL("kernel32", use_last_error=True)
LPW = ctypes.c_wchar_p

u.FindWindowW.argtypes = [LPW, LPW]
u.FindWindowW.restype = wt.HWND
u.FindWindowExW.argtypes = [wt.HWND, wt.HWND, LPW, LPW]
u.FindWindowExW.restype = wt.HWND
u.GetClassNameW.argtypes = [wt.HWND, ctypes.c_wchar_p, ctypes.c_int]
u.GetClassNameW.restype = ctypes.c_int
u.WindowFromPoint.argtypes = [wt.POINT]
u.WindowFromPoint.restype = wt.HWND
u.GetParent.argtypes = [wt.HWND]
u.GetParent.restype = wt.HWND
u.GetAncestor.argtypes = [wt.HWND, ctypes.c_uint]
u.GetAncestor.restype = wt.HWND
u.GetForegroundWindow.argtypes = []
u.GetForegroundWindow.restype = wt.HWND
u.IsWindowVisible.argtypes = [wt.HWND]
u.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
u.ScreenToClient.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
u.SendMessageW.argtypes = [wt.HWND, ctypes.c_uint, wt.WPARAM, wt.LPARAM]
u.SendMessageW.restype = ctypes.c_ssize_t
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
u.GetSystemMetrics.argtypes = [ctypes.c_int]
u.GetDoubleClickTime.argtypes = []
u.GetDoubleClickTime.restype = ctypes.c_uint
u.PostThreadMessageW.argtypes = [wt.DWORD, ctypes.c_uint, wt.WPARAM, wt.LPARAM]
u.SetWindowsHookExW.argtypes = [ctypes.c_int, ctypes.c_void_p, wt.HINSTANCE, wt.DWORD]
u.SetWindowsHookExW.restype = wt.HHOOK
u.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
u.CallNextHookEx.restype = ctypes.c_ssize_t
u.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
u.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, ctypes.c_uint, ctypes.c_uint]
k.GetCurrentThreadId.argtypes = []
k.GetCurrentThreadId.restype = wt.DWORD

k.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, ctypes.c_wchar_p]
k.CreateMutexW.restype = wt.HANDLE
k.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k.OpenProcess.restype = wt.HANDLE
k.VirtualAllocEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
k.VirtualAllocEx.restype = ctypes.c_void_p
k.VirtualFreeEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
k.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                 ctypes.POINTER(ctypes.c_size_t)]
k.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                ctypes.POINTER(ctypes.c_size_t)]
k.CloseHandle.argtypes = [wt.HANDLE]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wt.POINT),
                ("mouseData", wt.DWORD),
                ("flags", wt.DWORD),
                ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class LVHITTESTINFO(ctypes.Structure):
    _fields_ = [("pt", wt.POINT),
                ("flags", wt.UINT),
                ("iItem", ctypes.c_int),
                ("iSubItem", ctypes.c_int),
                ("iGroup", ctypes.c_int)]


WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t)


# ---------------------------------------------------------------- 桌面窗口
def class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(hwnd, buf, 256)
    return buf.value


def find_defview():
    progman = u.FindWindowW("Progman", None)
    if progman:
        dv = u.FindWindowExW(progman, None, "SHELLDLL_DefView", None)
        if dv:
            return dv
    found = []

    def _cb(hwnd, _lp):
        dv = u.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None)
        if dv:
            found.append(dv)
            return False
        return True

    u.EnumWindows(WNDENUMPROC(_cb), 0)
    return found[0] if found else None


def find_listview(defview):
    return u.FindWindowExW(defview, None, "SysListView32", None) if defview else None


def icons_visible(lv):
    return bool(lv) and bool(u.IsWindowVisible(lv))


DESKTOP_ROOTS = ("Progman", "WorkerW")
GA_ROOT = 2


def root_window(hwnd):
    """取顶层窗口（GetParent 对顶层窗口返回 0/所有者，不可靠，这里用 GetAncestor）"""
    if not hwnd:
        return None
    return u.GetAncestor(hwnd, GA_ROOT) or hwnd


def is_desktop_click(x, y):
    """只有在「桌面本体」上双击才算数。返回 (是否放行, 忽略原因)

    判据（全部满足）：
      1. 光标下的窗口所属顶层窗口是桌面外壳（Progman / WorkerW）
      2. 当前前台窗口也是桌面外壳 —— 双击任意应用窗口时前台是那个窗口，直接拦掉
    """
    hwnd = u.WindowFromPoint(wt.POINT(x, y))
    if not hwnd:
        return False, "光标下没有窗口"

    root = root_window(hwnd)
    cls = class_name(root)
    if cls not in DESKTOP_ROOTS:
        return False, "命中窗口 %s" % (cls or "?")

    fg = u.GetForegroundWindow()
    fg_cls = class_name(root_window(fg)) if fg else ""
    if fg and fg_cls not in DESKTOP_ROOTS:
        return False, "前台是 %s" % (fg_cls or "?")

    return True, ""


def hit_test_item(lv, x, y):
    """跨进程命中测试：返回 (iItem, flags)，iItem >= 0 表示点在某个图标上"""
    if not lv:
        return None
    pt = wt.POINT(x, y)
    u.ScreenToClient(lv, ctypes.byref(pt))

    pid = wt.DWORD(0)
    u.GetWindowThreadProcessId(lv, ctypes.byref(pid))
    hproc = k.OpenProcess(PROCESS_VM_OPERATION | PROCESS_VM_READ | PROCESS_VM_WRITE, False, pid.value)
    if not hproc:
        log("OpenProcess 失败 (pid=%s)" % pid.value)
        return None

    size = ctypes.sizeof(LVHITTESTINFO)
    addr = k.VirtualAllocEx(hproc, None, size, MEM_COMMIT, PAGE_READWRITE)
    result = None
    if addr:
        try:
            info = LVHITTESTINFO()
            info.pt = pt
            info.flags = 0
            info.iItem = -1
            info.iSubItem = 0
            info.iGroup = -1
            k.WriteProcessMemory(hproc, addr, ctypes.byref(info), size, None)
            u.SendMessageW(lv, LVM_HITTEST, 0, addr)
            out = LVHITTESTINFO()
            k.ReadProcessMemory(hproc, addr, ctypes.byref(out), size, None)
            result = (out.iItem, out.flags)
        finally:
            k.VirtualFreeEx(hproc, addr, 0, MEM_RELEASE)
    k.CloseHandle(hproc)
    return result


# ---------------------------------------------------------------- 切换
def toggle_icons(reason=""):
    defview = find_defview()
    if not defview:
        log("切换失败：找不到桌面窗口 (%s)" % reason)
        return False

    lv = find_listview(defview)
    before = icons_visible(lv)

    u.SendMessageW(defview, WM_COMMAND, CMD_TOGGLE_DESKTOP_ICONS, 0)
    time.sleep(0.35)

    lv2 = find_listview(defview) or lv
    after = icons_visible(lv2)

    if before == after:
        if lv2:
            u.ShowWindow(lv2, SW_HIDE if before else SW_SHOW)
            time.sleep(0.2)
            after = icons_visible(lv2)
            log("WM_COMMAND 无效，已用 ShowWindow 兜底 (%s)" % reason)
        else:
            log("切换失败：找不到图标层 (%s)" % reason)
            return False

    log("切换 %s -> %s  [%s]" % ("显示" if before else "隐藏",
                                 "显示" if after else "隐藏", reason))
    return before != after


# ---------------------------------------------------------------- 线程协作
_click_q = queue.Queue()
_last_event = [time.time()]
_last_toggle = [0.0]
_hook = [None]
_main_tid = [0]

DBL_SEC = max(0.15, (u.GetDoubleClickTime() or 500) / 1000.0)
DX = max(4, (u.GetSystemMetrics(SM_CXDOUBLECLK) or 4) // 2)
DY = max(4, (u.GetSystemMetrics(SM_CYDOUBLECLK) or 4) // 2)


def worker():
    """真正的判定与切换都在这里（不在钩子回调里）"""
    last = None
    while True:
        x, y, is_dbl = _click_q.get()
        now = time.time()

        if is_dbl:
            fire = True
        elif last and (now - last[0]) <= DBL_SEC and abs(x - last[1]) <= DX and abs(y - last[2]) <= DY:
            fire = True
        else:
            fire = False

        if not fire:
            last = (now, x, y)
            continue

        last = None                                  # 三连击不重复触发
        if now - _last_toggle[0] < 0.4:
            continue
        _last_toggle[0] = now

        try:
            ok, why = is_desktop_click(x, y)
            if not ok:
                if DEBUG:
                    log("忽略：%s (%d,%d)" % (why, x, y))
                continue
            lv = find_listview(find_defview())
            res = hit_test_item(lv, x, y)
            if res and res[0] is not None and res[0] >= 0:
                log("点在图标上，忽略 (%d,%d)" % (x, y))
                continue
            toggle_icons("双击 (%d,%d)" % (x, y))
        except Exception as e:
            log("处理异常：%r" % (e,))


def heartbeat():
    """周期性写日志：进程活着就留痕，方便事后判断是"死了"还是"没触发" """
    n = 0
    while True:
        time.sleep(60 if DEBUG else 300)
        n += 1
        log("心跳%d，最近鼠标事件 %.0fs 前，钩子句柄=%s"
            % (n, time.time() - _last_event[0], _hook[0]))


def watchdog():
    """长时间收不到鼠标事件 -> 让主线程重装钩子（静默，避免空闲时刷日志）"""
    last_report = 0.0
    while True:
        time.sleep(5)
        idle = time.time() - _last_event[0]
        if idle > 12:
            if DEBUG or time.time() - last_report > 600:
                log("疑似钩子失效（%.0fs 无鼠标事件），重装" % idle)
                last_report = time.time()
            u.PostThreadMessageW(_main_tid[0], WM_APP_REINSTALL, 0, 0)
            time.sleep(2)


def hook_proc(ncode, wparam, lparam):
    """只做一件事：把左键按下入队，然后立刻返回"""
    _last_event[0] = time.time()
    try:
        if ncode == HC_ACTION and wparam in (WM_LBUTTONDOWN, WM_LBUTTONDBLCLK):
            ms = ctypes.cast(ctypes.c_void_p(lparam),
                             ctypes.POINTER(MSLLHOOKSTRUCT)).contents
            _click_q.put((ms.pt.x, ms.pt.y, wparam == WM_LBUTTONDBLCLK))
            if DEBUG:
                log("click 0x%04X (%d,%d)" % (wparam, ms.pt.x, ms.pt.y))
    except Exception:
        pass
    return u.CallNextHookEx(_hook[0], ncode, wparam, lparam)


_cb = HOOKPROC(hook_proc)


def install_hook():
    if _hook[0]:
        u.UnhookWindowsHookEx(_hook[0])
        _hook[0] = None
    _hook[0] = u.SetWindowsHookExW(WH_MOUSE_LL, _cb, None, 0)
    if not _hook[0]:
        log("安装钩子失败，错误码 %s" % ctypes.get_last_error())
        return False
    _last_event[0] = time.time()
    return True


def _thread_excepthook(args):
    try:
        import traceback
        log("线程异常 %s: %s" % (args.thread.name if args.thread else "?",
                                "".join(traceback.format_exception(args.exc_type, args.exc_value,
                                                                  args.exc_traceback))))
    except Exception:
        pass


def main():
    threading.excepthook = _thread_excepthook
    k.CreateMutexW(None, True, "Global\\DesktopIconToggle_SingleInstance")
    if ctypes.get_last_error() == 183:      # ERROR_ALREADY_EXISTS
        if DEBUG:
            log("已有实例在运行，退出")
        return 0

    try:
        with open(PID_PATH, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass

    _main_tid[0] = k.GetCurrentThreadId()
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=watchdog, daemon=True).start()
    threading.Thread(target=heartbeat, daemon=True).start()

    if not install_hook():
        return 1
    log("已启动，pid=%s。双击桌面空白处即可切换图标显隐。" % os.getpid())

    try:
        msg = wt.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_APP_REINSTALL:
                install_hook()
                continue
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))
    except Exception:
        import traceback
        log("主线程异常：\n" + traceback.format_exc())
        return 2

    u.UnhookWindowsHookEx(_hook[0])
    log("收到退出消息，已退出")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:
        import traceback
        log("启动即崩溃：\n" + traceback.format_exc())
        raise
