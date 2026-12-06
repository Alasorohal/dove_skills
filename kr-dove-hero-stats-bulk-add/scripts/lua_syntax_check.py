"""用游戏自带 LuaJIT 检查插件 Lua 文件语法。"""
import ctypes
import sys
from pathlib import Path

DLL = "C:/Users/29140/Desktop/qwe/王国保卫战Dove版/lua51.dll"
BASE = Path("C:/Users/29140/Desktop/qwe/王国保卫战Dove版/mods/local/hero_stats_enhanced")

dll = ctypes.CDLL(DLL)
dll.luaL_newstate.restype = ctypes.c_void_p
dll.luaL_loadstring.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
dll.luaL_loadstring.restype = ctypes.c_int
dll.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
dll.lua_tolstring.restype = ctypes.c_char_p

files = sys.argv[1:] or [
    "hero_stats_enhanced.lua", "hero_stats_enhanced_templates.lua",
    "hero_stats_enhanced_config.lua", "hero_stats_enhanced_config_en.lua",
    "hero_stats_settings_ui.lua", "hero_stats_beastmaster_fix.lua",
    "hero_stats_muyrn_fix.lua", "hero_stats_summon_offsets.lua",
]
bad = 0
for name in files:
    src = (BASE / name).read_bytes().lstrip(b"\xef\xbb\xbf")
    L = dll.luaL_newstate()
    rc = dll.luaL_loadstring(L, src)
    if rc:
        bad += 1
        msg = dll.lua_tolstring(L, -1, None)
        print(f"FAIL {name}: {msg.decode('utf-8', 'replace') if msg else ''}")
    else:
        print(f"OK   {name}")
print("FAILED" if bad else "ALL OK")
sys.exit(1 if bad else 0)
