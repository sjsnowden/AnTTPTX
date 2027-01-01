# Which names of whole-number instructions have no test on the card (left.sh calls it). A name is that of an instruction with all its suffixes, as `add.sat.s32`; which part of a register a video
# instruction takes, its mask and its constants are not in it. What there is to test is every name that the syntax of PTX ISA 9.5 gives (DOCUMENT) and every one in the texts of src/Probe; what is
# tested, each name in the lines in doubt of the kernels that Suite.antt prints, also in a line that only brings another its operands. REASONS has the names that cannot have a test here, and why.
# The groups only sort: a name that no group takes is in `none`, which has to be empty.
import itertools, json, pathlib, re, sys

U, S, B, ORDER = "u16,u32,u64", "s16,s32,s64", "b16,b32,b64", "lt,le,gt,ge"
OF_4, TO, LANES, BY = "u32,s32,u64,s64", "u8,u16,u32,u64,s8,s16,s32,s64", "u8x4,s8x4,u16x2,s16x2", "/and./or./xor."
VU = "u32,s32"
# In braces is a choice; `/` begins one that may be left out.
DOCUMENT = f"""
  add.{{{U},{S},{LANES}}} add.sat.{{{VU},{LANES}}} sub.{{{U},{S},u8x4,s8x4}} sub.sat.{{s32,u8x4,s8x4}} {{mul,mad}}.{{hi,lo}}.{{{U},{S}}} {{mul,mad}}.wide.{{u16,s16,u32,s32}} mad.hi.sat.s32 mad24.hi.sat.s32
  {{mul24,mad24}}.{{hi,lo}}.{{{VU}}} {{sad,div,rem,min,max}}.{{{U},{S}}} abs.{{{S}}} neg.{{{S},s8x4}} {{min,max}}.{{{LANES}}} {{min,max}}.relu.{{s16x2,s32,s8x4}}
  {{popc,clz,brev,bfi}}.{{b32,b64}} {{bfind,bfind.shiftamt,bfe}}.{{{OF_4}}} fns.b32 bmsk.{{clamp,wrap}}.b32 clmad.{{hi,lo}}.u64 szext.{{clamp,wrap}}.{{{VU}}} {{dp4a,dp2a.lo,dp2a.hi}}.{{{VU}}}.{{{VU}}}
  {{and,or,xor,not}}.{{pred,{B}}} cnot.{{{B}}} lop3.{{/and./or.}}b32 shf.{{l,r}}.{{clamp,wrap}}.b32 shl.{{{B}}} shr.{{{B},{U},{S}}} prmt.b32{{/.f4e/.b4e/.rc8/.ecl/.ecr/.rc16}}
  {{add,sub}}.cc.{{{OF_4}}} {{addc,subc}}.{{/cc.}}{{{OF_4}}} mad.{{lo,hi}}.cc.{{{OF_4}}} madc.{{lo,hi}}.{{/cc.}}{{{OF_4}}}
  mov.{{pred,{B},b128,{U},{S},f32,f64}} selp.{{{B},{U},{S},f32,f64}} slct.{{{B},{U},{S}}}.s32
  setp.{{eq,ne}}.{{{BY}}}{{{B},{U},{S}}} setp.{{{ORDER}}}.{{{BY}}}{{{U},{S}}} setp.{{lo,ls,hi,hs}}.{{{BY}}}{{{U}}} set.{{eq,ne,{ORDER}}}.{{{LANES}}}
  set.{{eq,ne}}.{{{BY}}}{{{VU}}}.{{{B},{U},{S}}} set.{{{ORDER}}}.{{{BY}}}{{{VU}}}.{{{U},{S}}} set.{{lo,ls,hi,hs}}.{{{BY}}}{{{VU}}}.{{{U}}}
  cvt.{{/sat.}}{{{TO}}}.{{{TO}}} cvt.pack.sat.{{u16,s16}}.s32 cvt.pack.sat.{{u2,s2,u4,s4,u8,s8}}.s32.b32
  {{vadd,vsub,vabsdiff,vmin,vmax}}.{{{VU}}}.{{{VU}}}.{{{VU}}}{{/.sat}}{{/.add/.min/.max}} {{vshl,vshr}}.{{{VU}}}.{{{VU}}}.u32{{/.sat}}.{{clamp,wrap}}{{/.add/.min/.max}}
  vmad.{{{VU}}}.{{{VU}}}.{{{VU}}}{{/.po}}{{/.sat}}{{/.shr7/.shr15}} vset.{{{VU}}}.{{{VU}}}.{{eq,ne,{ORDER}}}{{/.add/.min/.max}}
  {{vadd,vsub,vavrg,vabsdiff,vmin,vmax}}{{2,4}}.{{{VU}}}.{{{VU}}}.{{{VU}}}{{/.sat/.add}} vset{{2,4}}.{{{VU}}}.{{{VU}}}.{{eq,ne,{ORDER}}}{{/.add}}"""
FRAME = {"ld", "st", "ret", "red", "bra", "sust"}  # what the frames of the kernels are made of
W32, W64, ALL = r"[subf]32", r"[subf]64", r"[subf](8|16|32|64)"

GROUPS = {
    # not whole numbers, or not a computation in registers
    "others": r"(atom|ldu|cp|cvta|createpolicy|applypriority|discard|prefetchu?|pmevent|nanosleep|setmaxnreg|bar|barrier|brx|call|membar|fence|mbarrier|jit|exit|trap|brkpt|tex|tld4|txq|suld|suq|sured|istypep|"
              r"alloca|stacksave|stackrestore|isspacep|vote|match|activemask|shfl|redux|tcgen05|wmma|multicast|wadd|sreg|testp|copysign|tanh|sin|cos|lg2|ex2|rcp|sqrt|rsqrt|fma|clusterlaunchcontrol|multimem|getctarank|mapa|elect|"
              r"copyimage|\$)(\..*)?|.*\.(b?f(8|16|32|64)|e4m3|e5m2|tf32)(x\d)?(\..*)?(?<!mov\.f32)(?<!mov\.f64)(?<!selp\.f32)(?<!selp\.f64)|mov\.(b32|b16)\.addr.*|mov\.v4\.u(16|32)",  # the last two read special registers
    "Lanes_set": r"vset[24]\..*",
    "Lanes_all": r"v(add|sub|avrg|absdiff|min|max)[24]\..*",
    "Scalar_mad": r"vmad\..*",
    "Scalar_set": r"vset\..*",
    "Scalar_shift": r"vsh[lr]\..*",
    "Scalar": r"v(add|sub|absdiff|min|max)\..*",
    "Compare": r"setp?\..*",
    "Conversions": r"cvt\..*",
    "Moves": r"(mov|selp)\..*|(and|or|xor|not)\.(b64|pred)|slct\.b16\.s32",
    "Carries": r"(add|sub|addc|subc)\.cc\..*|(addc|subc)\..*|madc\..*|mad\.(lo|hi)\.cc\..*",
    "Packed": r"(add|sub|min|max|neg)\..*x[24]",
    "Ratios": r"(div|rem)\.([su]64|s32)",
    "Dots": r"dp[24]a\..*",
    "Bitwise": r"(prmt|lop3|fns|clmad)\..*",
    "Shifts": r"(popc|clz|brev)\.b64|bfind\..*64|(shl|shr|bfe|bfi|shf|szext|bmsk)\..*",
    "Signed": r"(mul|mad)\.(hi|lo|wide)\..*|(mul|mad)24\..*|sad\.s16",
    "Words": r"(add|sub|abs|neg|cnot)\.[subf](16|32|64)|(add|sub)\.sat\..*|(min|max)\.relu\.s32",
    "Table": r".*",  # what the tables of equations have
}


def spellings(text):
    found = set()
    for line in text.split("\n"):
        for part in line.split(";"):
            part = re.sub(r"^\s*(\$?\w+:)?\s*(@!?%p\d+)?\s*", "", part.strip())
            m = re.match(r"([a-z][a-z0-9_]*(?:\.[A-Za-z0-9_:]+)*)\s+([%\[{0-9].*)", part)
            if m and m[1].split(".")[0] not in FRAME: found.add(m[1])
    return found


def expand(pattern):
    parts = [p[1:-1].split("/" if p.startswith("{/") else ",") if p.startswith("{") else [p] for p in re.findall(r"\{[^}]*\}|[^{]+", pattern)]
    return {"".join(choice) for choice in itertools.product(*parts)}


NO_WAY = "src/Ptx.antt has no way to write it"
REASONS = {  # each begins behind "without a test, for:"
    r"set\.\w+\.(and|or|xor)\.[us]32\.[bus]16": NO_WAY,
    r"slct\.[us]\d\d\.s32|shr\.b\d\d|(add|sub)\.s8x4|add\.s16x2": NO_WAY + " (it has the same under another name, .b for slct, .u for the others)",
    r"set\.\w+\.[us](8x4|16x2)": "only cards of the kind sm_107f have them",
    r"(mov|selp)\.s16": "the frame takes a name only if the instruction does the same under it, and here a number below 0 leaves its register not clean (`cut_signed` in src/Ptx.antt)",
    r"vmad\.(u32\.(s32\.\w+|u32\.s32)(?!(\.sat\.shr7)?$)|s32\.u32\.u32\.po)(\.\w+)*": "video instructions are not looked at further now; src/Ptx.antt has them, and vmad with another .dtype is tested",
}


def superset(to, from_):  # whether every number of a type is one of another
    return int(to[1:]) >= int(from_[1:]) if to[0] == from_[0] else to[0] == "s" and int(to[1:]) > int(from_[1:])


def group(name):
    for g, pattern in GROUPS.items():
        if re.fullmatch(pattern, name): return g
    return "none"


work, wanted = pathlib.Path(sys.argv[1]), sys.argv[2:]
if [g for g in wanted if g not in GROUPS]: sys.exit("the groups are " + ", ".join(GROUPS))
there = set().union(*(spellings(json.loads(p.read_text())) for p in work.glob("probe.*.json")))
tested = set()
for i, line in enumerate((work / "list.txt").read_text().splitlines()):  # line i begins with the number of the first line in doubt and how many there are
    first, count = map(int, line.split()[:2])
    lines = dict(re.findall(r"^L(\d+): (.*)$", (work / f"{i}.tested.ptx").read_text(), flags=re.M))
    tested |= set().union(*(spellings(lines[str(first + k)]) for k in range(count)))
if len(there) < 1000 or len(tested) < 100: sys.exit("the texts were not read")
document = {x for x in set().union(*map(expand, DOCUMENT.split())) if not (x.startswith("cvt.sat.") and superset(*x.split(".")[2:]))}  # where nothing can be cut PTX has no .sat
names = there | document
why = lambda name: next((r for pattern, r in REASONS.items() if re.fullmatch(pattern, name)), None)
left = 0
for g in GROUPS:
    if wanted and g not in wanted: continue
    all_ = {x for x in names if group(x) == g}
    if g == "others":
        if lost := sorted(all_ & document - tested): left += len(lost); print(f"{g}: of the whole-number names of the document it takes " + " ".join(lost))
        print(f"{g}: {len(all_)} names in src/Probe that are not looked at here: memory, floating point, control, special registers, what speaks to other threads" + "".join("\n  " + x for x in sorted(all_)) * bool(wanted))
        continue
    missing = sorted(all_ - tested)
    bare = [x for x in missing if not why(x)]
    left += len(bare)
    print(f"{g}: {len(all_)} names, {len(all_) - len(missing)} tested" + "".join("\n  NO TEST AND NO REASON: " + x for x in bare))
    for reason in dict.fromkeys(filter(None, map(why, missing))):
        those = [x for x in missing if why(x) == reason]
        print(f"  {len(those)} without a test, for: {reason}\n    " + " ".join(those))
if old := sorted(x for x in tested if why(x)): left += 1; print("HAS A TEST, AND A REASON FOR NONE: " + " ".join(old))
sys.exit(left > 0)
