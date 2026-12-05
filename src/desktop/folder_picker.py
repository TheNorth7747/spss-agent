"""Windows 原生现代文件夹选择器（基于系统自带 COM IFileOpenDialog，无额外依赖）。"""

from __future__ import annotations

import ctypes
import sys
import threading
from ctypes import wintypes
from pathlib import Path
from typing import Optional

_FOS_PICKFOLDERS = 0x00000020
_FOS_FORCEFILESYSTEM = 0x00000040
_SIGDN_FILESYSPATH = 0x80058000
_ERROR_CANCELLED_HR = 0x800704C7
_COINIT_APARTMENTTHREADED = 0x2
_CLSCTX_INPROC_SERVER = 0x1


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _pick_folder_win32(title: str, initial_dir: Optional[str]) -> Optional[str]:
    ole32 = ctypes.windll.ole32
    shell32 = ctypes.windll.shell32
    user32 = ctypes.windll.user32

    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CLSIDFromString.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(_GUID)]
    ole32.CLSIDFromString.restype = ctypes.c_long
    ole32.CoCreateInstance.argtypes = [
        ctypes.POINTER(_GUID),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    ole32.CoCreateInstance.restype = ctypes.c_long
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole32.CoTaskMemFree.restype = None

    shell32.SHCreateItemFromParsingName.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    shell32.SHCreateItemFromParsingName.restype = ctypes.c_long

    def _make_guid(guid_str: str) -> _GUID:
        g = _GUID()
        hr_g = ole32.CLSIDFromString(guid_str, ctypes.byref(g))
        if hr_g < 0:
            raise OSError(f"CLSIDFromString failed: 0x{hr_g & 0xFFFFFFFF:08X}")
        return g

    hr_init = ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
    com_initialized = hr_init in (0, 1)

    p_fod = ctypes.c_void_p()
    p_init_item = ctypes.c_void_p()
    p_res_item = ctypes.c_void_p()
    fod_release = None
    init_release = None
    res_release = None

    try:
        clsid_fod = _make_guid("{DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7}")
        iid_fod = _make_guid("{42f85136-db7e-439c-85f1-e4075d135fc8}")
        iid_shellitem = _make_guid("{43826d1e-e718-42ee-bc55-a1e261c37bfe}")

        hr = ole32.CoCreateInstance(
            ctypes.byref(clsid_fod),
            None,
            _CLSCTX_INPROC_SERVER,
            ctypes.byref(iid_fod),
            ctypes.byref(p_fod),
        )
        if hr < 0 or not p_fod.value:
            raise OSError(f"无法初始化系统文件对话框: 0x{hr & 0xFFFFFFFF:08X}")

        vtbl = ctypes.cast(
            ctypes.cast(p_fod, ctypes.POINTER(ctypes.c_void_p))[0],
            ctypes.POINTER(ctypes.c_void_p),
        )
        fod_release = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(vtbl[2])
        fod_show = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.HWND)(vtbl[3])
        fod_set_options = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.DWORD)(vtbl[9])
        fod_get_options = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)
        )(vtbl[10])
        fod_set_folder = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(vtbl[12])
        fod_set_title = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR)(vtbl[17])
        fod_get_result = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
        )(vtbl[20])

        opts = wintypes.DWORD()
        if fod_get_options(p_fod, ctypes.byref(opts)) >= 0:
            fod_set_options(p_fod, opts.value | _FOS_PICKFOLDERS | _FOS_FORCEFILESYSTEM)
        if title:
            fod_set_title(p_fod, title)

        start_dir: Optional[Path] = None
        if initial_dir and initial_dir.strip():
            cand = Path(initial_dir.strip()).expanduser()
            if cand.exists() and cand.is_dir():
                start_dir = cand
        if start_dir is None:
            desktop = Path.home() / "Desktop"
            if desktop.exists() and desktop.is_dir():
                start_dir = desktop

        if start_dir is not None:
            hr_item = shell32.SHCreateItemFromParsingName(
                str(start_dir),
                None,
                ctypes.byref(iid_shellitem),
                ctypes.byref(p_init_item),
            )
            if hr_item >= 0 and p_init_item.value:
                init_vtbl = ctypes.cast(
                    ctypes.cast(p_init_item, ctypes.POINTER(ctypes.c_void_p))[0],
                    ctypes.POINTER(ctypes.c_void_p),
                )
                init_release = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(init_vtbl[2])
                fod_set_folder(p_fod, p_init_item)

        hwnd = user32.GetForegroundWindow()
        hr_show = fod_show(p_fod, hwnd)
        if (hr_show & 0xFFFFFFFF) == _ERROR_CANCELLED_HR:
            return None
        if hr_show < 0:
            raise OSError(f"文件夹选择框异常关闭: 0x{hr_show & 0xFFFFFFFF:08X}")

        hr_res = fod_get_result(p_fod, ctypes.byref(p_res_item))
        if hr_res < 0 or not p_res_item.value:
            return None

        res_vtbl = ctypes.cast(
            ctypes.cast(p_res_item, ctypes.POINTER(ctypes.c_void_p))[0],
            ctypes.POINTER(ctypes.c_void_p),
        )
        res_release = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(res_vtbl[2])
        res_get_name = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR)
        )(res_vtbl[5])

        p_path = wintypes.LPWSTR()
        hr_name = res_get_name(p_res_item, _SIGDN_FILESYSPATH, ctypes.byref(p_path))
        if hr_name < 0 or not p_path.value:
            return None
        try:
            return str(p_path.value)
        finally:
            ole32.CoTaskMemFree(p_path)
    finally:
        if p_res_item.value and res_release:
            res_release(p_res_item)
        if p_init_item.value and init_release:
            init_release(p_init_item)
        if p_fod.value and fod_release:
            fod_release(p_fod)
        if com_initialized:
            ole32.CoUninitialize()


def pick_directory_dialog(
    title: str = "选择保存文件夹",
    initial_dir: Optional[str] = None,
) -> Optional[str]:
    """弹出系统原生文件夹选择框，用户确认返回路径，取消返回 None。"""
    if sys.platform != "win32":
        raise RuntimeError("当前仅支持 Windows 原生文件夹选择器")

    result: list[Optional[str]] = [None]
    error: list[BaseException] = []

    def _runner() -> None:
        try:
            result[0] = _pick_folder_win32(title=title, initial_dir=initial_dir)
        except BaseException as exc:  # pragma: no cover
            error.append(exc)

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    thread.join()

    if error:
        raise error[0]
    return result[0]
