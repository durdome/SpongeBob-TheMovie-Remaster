# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 durdome <https://github.com/durdome>
import ctypes, ctypes.wintypes as wt, struct, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
LOAD_LIBRARY_AS_DATAFILE = 2
RT_ICON, RT_GROUP_ICON = 3, 14
k32.LoadLibraryExW.argtypes = [wt.LPCWSTR, wt.HANDLE, wt.DWORD]; k32.LoadLibraryExW.restype = wt.HMODULE
k32.FreeLibrary.argtypes = [wt.HMODULE]; k32.FreeLibrary.restype = wt.BOOL
k32.BeginUpdateResourceW.argtypes = [wt.LPCWSTR, wt.BOOL]; k32.BeginUpdateResourceW.restype = wt.HANDLE
k32.UpdateResourceW.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, wt.WORD, ctypes.c_void_p, wt.DWORD]
k32.UpdateResourceW.restype = wt.BOOL
k32.EndUpdateResourceW.argtypes = [wt.HANDLE, wt.BOOL]; k32.EndUpdateResourceW.restype = wt.BOOL
ENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMODULE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
k32.EnumResourceNamesW.argtypes = [wt.HMODULE, ctypes.c_void_p, ENUMPROC, ctypes.c_void_p]
k32.EnumResourceNamesW.restype = wt.BOOL
LANGPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMODULE, ctypes.c_void_p, ctypes.c_void_p, wt.WORD, ctypes.c_void_p)
k32.EnumResourceLanguagesW.argtypes = [wt.HMODULE, ctypes.c_void_p, ctypes.c_void_p, LANGPROC, ctypes.c_void_p]
k32.EnumResourceLanguagesW.restype = wt.BOOL

def parse_ico(path):
    b = open(path, "rb").read()
    res, typ, cnt = struct.unpack_from("<HHH", b, 0)
    assert res == 0 and typ == 1
    out = []
    for i in range(cnt):
        w,h,cc,r,pl,bpp,size,off = struct.unpack_from("<BBBBHHII", b, 6+i*16)
        out.append((w,h,cc,r,pl,bpp,size,b[off:off+size]))
    return out

def pname(n):
    return ctypes.c_void_p(n) if isinstance(n, int) else ctypes.cast(n, ctypes.c_void_p)

def enum_res(hmod, rtype):
    names = []
    def cb(h, t, n, l):
        names.append(n if (n is not None and n < 0x10000) else ctypes.wstring_at(n)); return True
    k32.EnumResourceNamesW(hmod, ctypes.c_void_p(rtype), ENUMPROC(cb), None)
    return names

def enum_lang(hmod, rtype, name):
    langs = []
    def cb(h_, t, n, l, p):
        langs.append(l); return True
    k32.EnumResourceLanguagesW(hmod, ctypes.c_void_p(rtype), pname(name), LANGPROC(cb), None)
    return langs

def set_icon(exe_path, ico_path, lang=0x409):
    entries = parse_ico(ico_path)
    h = k32.LoadLibraryExW(exe_path, None, LOAD_LIBRARY_AS_DATAFILE)
    assert h, ctypes.get_last_error()
    groups = enum_res(h, RT_GROUP_ICON)
    icons = enum_res(h, RT_ICON)
    old = []
    for rtype, names in ((RT_GROUP_ICON, groups), (RT_ICON, icons)):
        for nm in names:
            for lg in enum_lang(h, rtype, nm):
                old.append((rtype, nm, lg))
    if groups and not old:
        pass
    h = k32.LoadLibraryExW(exe_path, None, LOAD_LIBRARY_AS_DATAFILE)
    glangs = enum_lang(h, RT_GROUP_ICON, groups[0]) if groups else []
    k32.FreeLibrary(h)
    if glangs:
        lang = glangs[0]
    print("before: groups", groups, "icons", icons, "entries", len(entries), "langs", old, "use lang", hex(lang))
    hu = k32.BeginUpdateResourceW(exe_path, False)
    assert hu, ("begin", ctypes.get_last_error())
    gname = groups[0] if groups else 1
    for rtype, nm, lg in old:
        r = k32.UpdateResourceW(hu, ctypes.c_void_p(rtype), pname(nm), lg, None, 0)
        assert r, ("del", rtype, nm, lg, ctypes.get_last_error())
    for i, e in enumerate(entries, 1):
        data = e[7]
        r = k32.UpdateResourceW(hu, ctypes.c_void_p(RT_ICON), ctypes.c_void_p(i), lang, data, len(data))
        assert r, ("upd icon", i, ctypes.get_last_error())
    grp = bytearray(struct.pack("<HHH", 0, 1, len(entries)))
    for i, e in enumerate(entries, 1):
        w,h,cc,r,pl,bpp,size,data = e
        grp += struct.pack("<BBBBHHIH", w, h, cc, r, pl, bpp, size, i)
    r = k32.UpdateResourceW(hu, ctypes.c_void_p(RT_GROUP_ICON), pname(gname), lang, bytes(grp), len(grp))
    assert r, ("upd grp", ctypes.get_last_error())
    r = k32.EndUpdateResourceW(hu, False)
    assert r, ("end", ctypes.get_last_error())
    h = k32.LoadLibraryExW(exe_path, None, LOAD_LIBRARY_AS_DATAFILE)
    print("after: groups", enum_res(h, RT_GROUP_ICON), "icons", enum_res(h, RT_ICON))
    k32.FreeLibrary(h)

if __name__ == "__main__":
    set_icon(sys.argv[1], sys.argv[2])
