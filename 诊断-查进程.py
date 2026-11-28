# -*- coding: utf-8 -*-
"""诊断：列出相关进程 + 检查目录里的标志文件"""
import ctypes, ctypes.wintypes as wt, os, time

k = ctypes.WinDLL("kernel32", use_last_error=True)


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD),
                ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


k.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k.CreateToolhelp32Snapshot.restype = wt.HANDLE
k.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]

snap = k.CreateToolhelp32Snapshot(0x00000002, 0)
pe = PROCESSENTRY32W()
pe.dwSize = ctypes.sizeof(pe)
found = []
if k.Process32FirstW(snap, ctypes.byref(pe)):
    while True:
        found.append((pe.th32ProcessID, pe.szExeFile))
        if not k.Process32NextW(snap, ctypes.byref(pe)):
            break
k.CloseHandle(snap)

print("时间:", time.strftime("%H:%M:%S"))
print("--- python / wscript / cscript 进程 ---")
hit = [(p, n) for p, n in found if n.lower().startswith(("python", "wscript", "cscript"))]
print("\n".join("  %6d  %s" % (p, n) for p, n in hit) or "  (无)")

print("--- 目录标志文件 ---")
here = os.path.dirname(os.path.abspath(__file__))
for f in sorted(os.listdir(here)):
    print("  " + f)
