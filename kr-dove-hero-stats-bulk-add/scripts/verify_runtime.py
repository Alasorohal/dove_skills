"""离线跑 15 个新 apply：空壳压测 + 倍率断言 + 幂等断言。"""
import ctypes
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import gen_hero_stats_new as G  # noqa: E402

BASE = Path("C:/Users/29140/Desktop/qwe/王国保卫战Dove版/mods/local/hero_stats_enhanced")
STUBS = HERE / "verify_stubs.lua"
HARNESS = HERE / "verify_harness.lua"


def make_stubs():
    lines = ["return {"]
    for name in G.NAMES:
        d = G.parse_hero(name)
        ls = ", ".join(f"{k} = {G.lua_arr(v)}" for k, v in d["ls"].items())
        skills = []
        for sk, fields in d["skills"].items():
            vals = ", ".join(
                f"{f} = {G.lua_arr(v) if isinstance(v, list) else G.fmt_num(v)}"
                for f, v in fields.items())
            skills.append(f"{sk} = {{{vals}}}")
        melee = ", ".join("{cooldown=1,min_range=0,max_range=60}" for _ in range(3))
        ranged = ", ".join("{cooldown=2,min_range=0,max_range=200}" for _ in range(4))
        timed = ", ".join("{cooldown=10}" for _ in range(max([i for i, _ in d["timed"]] or [0]) + 1))
        comps = ", ".join(f"{k} = {{cooldown={G.fmt_num(v)}}}"
                          for k, v in d["comps"].items()
                          if k not in {"regen", "dodge", "idle_flip", "melee", "ranged"})
        lines.append(f"\thero_{name} = {{ hero = {{ level_stats = {{{ls}}}, skills = {{{', '.join(skills)}}} }}, "
                  f"motion = {{max_speed={G.fmt_num(d['speed'])}}}, health = {{dead_lifetime={G.fmt_num(d['dead'])}}}, "
                  f"melee = {{attacks={{{melee}}}}}, ranged = {{attacks={{{ranged}}}}}, "
                  f"timed_attacks = {{list={{{timed}}}}}, {comps} }},")
    lines.append("}")
    STUBS.write_text("\n".join(lines), encoding="utf-8")


HARNESS_CODE = r'''
config = assert(loadstring(CONFIG_SRC, "config.lua"))()
log = { info = function() end, error = function() end }
STUBS_TABLE = assert(loadstring(STUB_SRC, "stubs.lua"))()
local stubs = STUBS_TABLE
E = { get_template = function(self, n) return STUBS_TABLE[n] end }
local src = APPLY_SRC:gsub("local function apply_", "function apply_")
assert(loadstring(src, "gen_apply.lua"))()

local names = {...}
local fails = 0
for _, name in ipairs(names) do
  local st = stubs["hero_" .. name]
  local orig = st.hero.level_stats.hp_max[1]
  local prefix = PREFIXES[name] or (name .. "_")
  local key = prefix .. "hp_max_factor"
  config[key] = 2.0
  local fn = _G["apply_" .. prefix:sub(1, -2)]
  if type(fn) ~= "function" then
    print("FAIL " .. name .. ": apply not defined"); fails = fails + 1
  else
    local ok, err = pcall(fn)
    if not ok then
      print("FAIL " .. name .. ": " .. tostring(err)); fails = fails + 1
    else
      local v1 = st.hero.level_stats.hp_max[1]
      local expect = math.floor(orig * 2.0)
      if v1 ~= expect then
        print("FAIL " .. name .. ": hp " .. tostring(v1) .. " != " .. expect
              .. " cfg=" .. tostring(config[key])
              .. " st=" .. tostring(st) .. " got=" .. tostring(E:get_template("hero_" .. name))
              .. " nstub=" .. tostring((function() local n=0 for _ in pairs(stubs) do n=n+1 end return n end)()))
        fails = fails + 1
      else
        local ok2, err2 = pcall(fn)
        if not ok2 or st.hero.level_stats.hp_max[1] ~= v1 then
          print("FAIL " .. name .. ": not idempotent " .. tostring(err2)); fails = fails + 1
        else
          print("OK   " .. name .. " hp " .. orig .. " -> " .. v1)
        end
      end
    end
  end
  config[key] = 1.0
  pcall(fn)
end
print(fails == 0 and "ALL OK" or ("FAILED " .. fails))
'''


def main():
    if len(sys.argv) > 1:
        names = sys.argv[1:]
    else:
        names = G.NAMES
    make_stubs()
    HARNESS.write_text(HARNESS_CODE, encoding="utf-8")

    dll = ctypes.CDLL("C:/Users/29140/Desktop/qwe/王国保卫战Dove版/lua51.dll")
    dll.luaL_newstate.restype = ctypes.c_void_p
    dll.luaL_loadfile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    dll.luaL_loadfile.restype = ctypes.c_int
    dll.lua_pcall.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    dll.lua_pcall.restype = ctypes.c_int
    dll.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    dll.lua_tolstring.restype = ctypes.c_char_p

    L = dll.luaL_newstate()
    dll.luaL_openlibs.argtypes = [ctypes.c_void_p]
    dll.luaL_openlibs(L)
    args = ["arg"]  # first arg passed to chunk is... use table.arg pattern below
    # 把英雄名作为全局变量传入，chunk 里的 {...} 改为读 NAMES
    code = HARNESS_CODE.replace("local names = {...}",
                                "local names = NAMES")
    def lua_long(s):
        s = s.decode("utf-8-sig")
        assert "]==]" not in s
        return "[==[" + s + "]==]"

    config_src = (BASE / "hero_stats_enhanced_config.lua").read_bytes()
    apply_src = (HERE / "gen_apply.lua").read_bytes()
    stub_src = STUBS.read_bytes()
    prefix = ("NAMES = {" + ",".join('"' + n + '"' for n in names) + "}\n"
              + "PREFIXES = {" + ",".join(f'["{n}"] = "{G.PREFIX.get(n, n + "_")}"' for n in names) + "}\n"
              + "CONFIG_SRC = " + lua_long(config_src) + "\n"
              + "STUB_SRC = " + lua_long(stub_src) + "\n"
              + "APPLY_SRC = " + lua_long(apply_src) + "\n")
    src = (prefix + code).encode("utf-8")
    dll.luaL_loadstring.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    dll.luaL_loadstring.restype = ctypes.c_int
    rc = dll.luaL_loadstring(L, src)
    if rc:
        print("harness syntax error:", dll.lua_tolstring(L, -1, None))
        return 1
    rc = dll.lua_pcall(L, 0, 0, 0)
    if rc:
        print("harness runtime error:", dll.lua_tolstring(L, -1, None))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
