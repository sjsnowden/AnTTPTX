#!/usr/bin/env python3
# Which instructions are printed but not yet read back: exits 0 only if there is none.
# usage: unread.py [-a] [GROUP ...]     without a GROUP: all. -a: every name, not only the first ones.
# The reader (src/Read) and the theorem that it undoes the printer (src/Print/Opened/Pieces/Said/RoundTrip.antt) have a file for each group of
# instructions. This takes the constructors of `Instr`, and of every type below it, from the definitions, makes instructions of them in every form, and
# has AnTT compute for each whether the theorem covers its line (`can_line`). What is not covered is listed, unless the definitions refuse it
# whatever the launch and the registers are (its meaning is `wrong`) or the printer has no text for it. Then it does the same with everything that can
# stand around an instruction: marks, cache operators, a policy, other names, predicate constants, an address with a name.
# So it sees a constructor that is new, and one that no group has yet is listed under "no group"; and it sees a decoration that the definitions take
# and the reader does not.
# It tries numbers and registers only as samples. If there are more than FULL forms of a constructor, it tries those that differ from a plain one in
# at most two places. A constructor of which no sample is acceptable is listed as "never accepted": there the samples may be at fault.
# NOT_TO_READ has the texts that no reader may take, each with its reason. They are counted in the output, and do not make the exit code 1.
# ANTT names another AnTT program.
import collections, itertools, json, os, pathlib, re, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
ANTT = os.environ.get("ANTT", str(HERE / "../rattle/rattle/build/cargo/release/antt"))
FULL, AROUND = 65000, 120

# Each constructor, with the constructor of Instr that it stands in, and its group: the file below src/Print/Opened/Pieces/Said and src/Read.
GROUPS = {
    "Operands": "",                                      # constant expressions, in any instruction: read by a place, not by a table
    "First": "mov special address param to_global low_half binary mul_wide shl shr setp bra bar ret unary count two packed three three32 mul_wide_s mad_wide clmad"
             " shr_s bfe bfi carry carry_mad set_if set_with setp_with selp lop3_with join not_p mov_p cvt join_halves split_halves load_at store_at load_small"
             " store_small bar_warp shfl vote ballot match_any match_all redux elect activemask exit to_generic generic_of space_address isspacep load_nc neg_s8x4"
             " setp_two pack_two pack_into bar_popc bar_red barrier fp.arith fp.fused fp.rcp fp.fsqrt fp.turn fp.copysign fp.testp"
             " video.vbin video.vshift video.vset",
    "Atoms": "red_xor atom red fold redux_f",
    "Mbarriers": "async.at_barrier async.pending_count",
    "Copies": "async.copy async.copy_commit async.copy_wait async.copy_wait_all async.bulk_in async.bulk_out async.bulk_reduce async.bulk_prefetch"
              " async.bulk_priority async.bulk_commit async.bulk_wait async.proxy_fence",
    "Clusters": "in_cluster.map_to in_cluster.rank_of in_cluster.is_explicit in_cluster.fence_shared in_cluster.fence_init async.store_async async.red_async"
                " async.cluster_arrive async.cluster_wait async.at_barriers async.bulk_to_cluster async.bulk_to_peer async.reduce_to_peer async.store_to_peer"
                " async.red_to_peer async.try_cancel async.is_cancelled async.first_cancelled async.first_cancelled_all async.set_registers",
    "Multimem": "async.multimem",
    "Wide": "load128 store128 atom128",
    "Shorts": "sh byte",
    "Fences": "store_zeros fence membar_at prefetch applypriority alloca stacksave stackrestore misc",
    "Halves": "fp.loosely fp.extreme fp.extreme3 fp.approx fp.adiv fp.fused_relu fp.fused_oob fp.fset fp.fsetp fp.fsetp2 fp.iset fp.fslct fp.fcvt_to_whole fp.fcvt_from_whole"
              " fp.fcvt fp.mixed fp.mixed_fma fp.fcvt_narrow fp.fcvt_pair fp.fcvt_rs fp.fcvt_tf32 fp.fcvt_small fp.fcvt_small_from fp.fcvt_large fp.fcvt_rs4"
              " fp.alt_add fp.alt_mul fp.alt_fma",
    "Lanes": "video.vmad video.vsimd video.vsimdset",
    "Moved": "memory.move_in memory.move_out",
    "Forms": "form",
    "Extras": "extra",
}
# Text that is not one line's own: it stands outside the lines, or names what does. No group can have it.
OUTSIDE = ("func call call_at uni function_address table_entry take_param put_result param_address result_address declare note brx local_address const_address"
           " memory.partly misc.pragma misc.labelled").split()
OUTSIDE_SPELLINGS = {"as_vector", "as_colours"}         # these name a vector register that a line declares
# What the printer writes and the definitions do not refuse by the form alone, and the reader must not take for this instruction: by the text, or from "(" on
# by the instruction.
NOT_TO_READ = [
    (r"^atom\S*\.param::entry\b", "atom is for .global, .shared and generic addresses (§9.7.15.5)"),
    (r"^red\S*\.(exch|cas)\b", "red has no .exch and no .cas (§9.7.15.6)"),
    (r"^(atom|red)\S*\.(inc|dec)\S*\.u64\b", ".inc and .dec are only for .u32 (§9.7.15.5, .6)"),
    (r"^(ld|st)\S*\.v8\.b64\b", ".v8 is only for types of 32 bits (§9.7.10.8, .11)"),
    (r"^cp\.async\.bulk\S*\.ignore_oob\S*\.mbarrier::report", "the report belongs to the completion mechanism, in front of .ignore_oob (§9.7.10.28.4.1)"),
    (r"^applypriority\.(shared|local|const|param)", "applypriority is for .global and generic addresses (§9.7.10.17)"),
    (r"^prefetch\.(shared|const|param)", "prefetch is for .global, .local and generic addresses (§9.7.10.16)"),
    (r"^prefetch\.local\.L(1::|2::)", "prefetch with a size or a priority is for .global and, with a size, generic addresses (§9.7.10.16)"),
    (r"^createpolicy\S*\.L2::\w+\.L2::evict_(last|normal)\b", "the second priority is .L2::evict_first or .L2::evict_unchanged (§9.7.10.21)"),
    (r"^barrier\.(cta\.)?arrive(\.aligned)? %?\w+;?$", "barrier.arrive has to have a number of threads (§9.7.15.1)"),
    (r"^isspacep ", "isspacep has to name a space (§9.7.10.22)"),
    (r"^\(atom \S+ (?!a_cas).* \((?!imm 0\)\)$)[^()]*\)\)$", "an `atom` has a second operand only with .cas; it is read back with 0 there"),
    (r"^\(red \S+ a_xor w32 ", "red.xor.b32 is read as `red_xor`, whose meaning has words of its own for it"),
    (r"^sub\.[us](32|64) ", "a `carry` that neither reads nor sets the carry has the text of the plain sub, which is read as that; the two do not do the same in every state"),
]
PLAIN = {"Space": "global", "Item": "(item (k32 sgn) in32)", "Location": "(at_register w64 # #)", "Kind": "(k32 uns)", "Held": "in32", "Found ℕ in a list": "(found #)"}
# Samples of what wants so many registers that none of those made here is acceptable.
MORE = {
    "extra.compress": ["(extra (compress one_byte false 1 (10 ∷ []) (11 ∷ []) (1 ∷ 2 ∷ []) 3))"],
    "extra.decompress": ["(extra (decompress one_byte false 2 4 1 (1 ∷ []) (2 ∷ []) (3 ∷ [])))"],
}
DECORATION = ["named", "constant_too", "spelled", "hinted_by", "manner"]


def split(text, mark):
    parts, depth, now = [], 0, ""
    for w in re.split(r"(→|×|\(|\)|;)", text):
        depth += (w == "(") - (w == ")")
        if w == mark and depth == 0: parts.append(now.strip()); now = ""
        else: now += w
    return parts + [now.strip()]


def bare(t):
    t = t.strip()
    return t[1:-1].strip() if t.startswith("(") and t.endswith(")") and len(split(t, "→")) == 1 and t.count("(") == 1 + t[1:-1].count("(") else t


def types():
    found, home = {}, {}
    for f in ("Ptx", "Float", "Video", "Constant"):
        s = re.sub(r"--.*", "", (HERE / f"src/{f}.antt").read_text())
        for m in re.finditer(r"^pub (data|record) (\w+)([^\n]*?): Type 0 where\n((?:[ ]+[^\n]*\n|\n)+)", s, re.M):
            what, name, body = m[1], m[2], m[4]
            if name in found: continue
            cons = []
            for l in re.finditer(r"^  (?:pub )?([\w']+) : ([^\n]*(?:\n    [^\n]*)*)", body, re.M):
                parts, args = split(" ".join(l[2].split()), "→"), []
                if what == "record": cons.append((l[1], [(l[1], parts[0])])); continue
                home.setdefault(l[1], f)
                for p in parts[:-1]:
                    q = re.match(r"^\(([\w' ]+) : (.*)\)$", p)
                    args += [(x, q[2]) for x in q[1].split()] if q else [("", p)]
                cons.append((l[1], args))
            found[name] = (what, cons)
    return found, home


TYPES, HOME = types()


def samples(t, listed=False):
    """Every form of a type, # for a number or a register."""
    t = bare(t)
    if t.startswith("Found "): return ([] if listed else ["missing"]) + [f"(found {x})" for x in samples(t[6:])] + (["missing"] if listed else [])
    if t.startswith("List "):
        es = samples(t[5:], True)
        return ["(" + " ∷ ".join([e.replace("#", str(k)) for k in range(n)] + ["[]"]) + ")" for n in (1, 2, 4, 8) for e in es]
    if len(split(t, "×")) > 1: return ["(" + ", ".join(x) + ")" for x in itertools.product(*[samples(y) for y in split(t, "×")])]
    if t == "Bool": return ["false", "true"]
    if t == "ℕ": return ["#"]
    if t == "Operand": return ["(reg #)"]
    if t not in TYPES: return ["#"]
    what, cons = TYPES[t]
    if what == "record":
        return ["(record { " + "; ".join(f"{c[0]} = {x}" for c, x in zip(cons, v)) + " })" for v in itertools.product(*[samples(c[1][0][1]) for c in cons])]
    return [v for c, args in cons for v in forms(c, args)]


def forms(c, args):
    return [f"({c} {' '.join(v)})" if args else c for v in itertools.product(*[samples(y) for _, y in args])]


def plain(t):
    t = bare(t)
    if t in PLAIN: return PLAIN[t]
    if t.startswith("List (Found") or t.startswith("List Found"): return "(found 0 ∷ [])" if "ℕ" in t else "(found (reg 0) ∷ [])"
    return samples(t)[0]


def few(c, args):
    """Those that differ from a plain one in at most two places; a record counts as its fields."""
    places = []
    for _, t in args:
        t = bare(t)
        if t in TYPES and TYPES[t][0] == "record": places += [(f, a[0][1], t) for f, a in TYPES[t][1]]
        else: places.append(("", t, None))
    base, every = [plain(t) for _, t, _ in places], [samples(t) for _, t, _ in places]
    def built(v):
        out, k = [], 0
        for _, t in args:
            t = bare(t)
            if t in TYPES and TYPES[t][0] == "record":
                n = len(TYPES[t][1]); out.append("(record { " + "; ".join(f"{places[k + j][0]} = {v[k + j]}" for j in range(n)) + " })"); k += n
            else: out.append(v[k]); k += 1
        return f"({c} {' '.join(out)})"
    seen = {built(base): None}
    for i, j in itertools.combinations(range(len(places)), 2):
        for x in every[i]:
            for y in every[j]:
                v = list(base); v[i] = x; v[j] = y; seen[built(v)] = None
    return list(seen)


def size(t):
    t = bare(t)
    if t.startswith("Found "): return 1 + size(t[6:])
    if t.startswith("List "): return 4 * size(t[5:])
    if len(split(t, "×")) > 1: return product(size(y) for y in split(t, "×"))
    if t == "Bool": return 2
    if t not in TYPES or t in ("ℕ", "Operand"): return 1
    return (product if TYPES[t][0] == "record" else sum)(product(size(y) for _, y in a) for _, a in TYPES[t][1])


def product(xs):
    r = 1
    for x in xs: r *= x
    return r


def numbered(x):
    n = itertools.count(1)
    return re.sub("#", lambda m: str(next(n)), x)


def constructors():
    """Each with the name it has in GROUPS, how it is written inside Instr, and its arguments."""
    for c, args in TYPES["Instr"][1]:
        inner = bare(args[0][1]) if len(args) == 1 else None
        if inner in TYPES and TYPES[inner][0] == "data" and inner not in ("Instr", "Operand", "Note", "Scope"):
            for d, more in TYPES[inner][1]: yield f"{c}.{d}", f"({c} %s)", d, more
        else: yield c, "%s", c, args


def group_of(name):
    if name in OUTSIDE or name.split(".")[0] in OUTSIDE: return "outside"
    for g, names in GROUPS.items():
        if name in names.split() or name.split(".")[0] in names.split(): return g
    return "no group"


def instructions(wrap, c, args):
    forms_ = forms(c, args) if product(size(t) for _, t in args) <= FULL else few(c, args)
    out = dict.fromkeys(wrap % numbered(x) for x in forms_)
    # An operand may be a number or a constant expression too.
    spread = list(out)[:: max(1, len(out) // 60)]
    for x in spread:
        for m in re.finditer(r"\(reg (\d+)\)", x):
            out[x[: m.start()] + "(imm 5)" + x[m.end():]] = None
    return list(out)


HEAD = """from isa.Print.Opened.Pieces.Said.RoundTrip use can_line, reading
from isa.Print.Opened.Pieces use Kernel_around
from isa.Print use shown
from isa.Num use either
from isa.Read.Slot use as_b128, as_b16, as_b8
from std.List use List, [], ◌∷◌
from std.Bool use Bool, cond, false, true
from std.Path use refl, ◌≡◌
from Prim.Native.Nat use ℕ
from Prim.Native.String use String
%s
around : List Width → Kernel_around
around ws = record { lines = 100; given = ws; more = record { prefix = "%%h"; type = as_b16; many = 256 } ∷ record { prefix = "%%b"; type = as_b8; many = 256 } ∷ record { prefix = "%%q"; type = as_b128; many = 3 } ∷ []; variables = []; entry = "kernel" }

-- Parameters of 64 bits, or of 32.
covered : List Line → List Bool
covered [] = []
covered (l ∷ ls) = either (can_line (around (w64 ∷ w64 ∷ w64 ∷ w64 ∷ w64 ∷ w64 ∷ [])) l) (can_line (around (w32 ∷ w32 ∷ w32 ∷ w32 ∷ w32 ∷ w32 ∷ [])) l) ∷ covered ls

abbrev what : Launch → (b t : ℕ) → Local → Line → Want
what L b t l (a_line g d i) = decorated_meaning L b t l d i

shut : (c : Bool) (x y : Want) → x ≡ wrong → y ≡ wrong → cond c x y ≡ wrong
shut true x y h k = h
shut false x y h k = k

texts : List Line → List String
texts [] = []
texts (l ∷ ls) = shown l ∷ texts ls

"""
LIMITS = ["prlimit", "--as=8000000000", "timeout", "300"]
OWN = ["Width", "Want", "wrong", "Launch", "Local", "Line", "a_line", "decorated_meaning", "always", "w32", "w64"]


class Asker:
    def __init__(self, folder):
        self.folder = folder
        mounts = {k: str((HERE / v).resolve()) for k, v in json.loads((HERE / "antt-project.json").read_text())["mounts"].items()}
        (folder / "src").mkdir()
        (folder / "src/Lib.antt").write_text("mod Asked\n")
        (folder / "antt-project.json").write_text(json.dumps({"name": "asked", "mounts": {**mounts, "isa": str(HERE)}, "native-extensions": ["nat", "char", "string"]}))

    def write(self, lines, s):
        by = collections.defaultdict(list); by["Ptx"] += OWN
        for w in sorted({w for l in lines for w in re.findall(r"[A-Za-z_][\w']*", re.sub(r"(\w+) =", "", l))}):
            if w in HOME and w not in OWN: by[HOME[w]].append(w)
        (self.folder / "src/Asked.antt").write_text(HEAD % "".join(f"from isa.{m} use {', '.join(v)}\n" for m, v in by.items()) + s)

    def ask(self, lines, question, batch=500):
        """What `question` gives for each line."""
        out = []
        for k in range(0, len(lines), 5000):
            part = lines[k: k + 5000]
            kind = {"covered": "List Bool", "texts": "List String"}[question]
            s = ""
            for b in range(0, len(part), batch):
                s += f"asked{b} : {kind}\nasked{b} = {question} (" + "\n  ∷ ".join(part[b: b + batch] + ["[]"]) + ")\n\n"
            self.write(part, s)
            for b in range(0, len(part), batch):
                r = subprocess.run(LIMITS + [ANTT, "nf", "--whole", "-j", "3", "src/Asked.antt", f"asked{b}"], cwd=self.folder, capture_output=True, text=True, stdin=subprocess.DEVNULL)
                n = len(part[b: b + batch])
                got = elements(r.stdout)
                if r.returncode or len(got) != n:
                    c = subprocess.run([ANTT, "check", "src/Asked.antt"], cwd=self.folder, capture_output=True, text=True, stdin=subprocess.DEVNULL)
                    sys.exit(f"AnTT gave no answer ({len(got)} of {n}):\n{(r.stderr + c.stdout + c.stderr)[:3000]}")
                out += got
        return out


    def refused(self, lines):
        """Whether its form alone refuses it, whatever the launch and the registers are: AnTT proves that its meaning is `wrong`. The meaning may
        first ask for something of the launch, such as where an address lies, and be `wrong` either way (`shut`, up to twice)."""
        out = {x: False for x in lines}
        for proof in ("refl", "shut _ _ _ refl refl", "shut _ _ _ refl (shut _ _ _ refl refl)", "shut _ _ _ (shut _ _ _ refl refl) refl"):
            left = [x for x in out if not out[x]]
            for k in range(0, len(left), 1000):
                part = left[k: k + 1000]
                self.write(part, "".join(f"meant{n} : (L : Launch) (b t : ℕ) (l : Local) → what L b t l ({x}) ≡ wrong\nmeant{n} L b t l = {proof}\n\n" for n, x in enumerate(part)))
                r = subprocess.run(LIMITS + [ANTT, "report", "--no-advice", "src/Asked.antt"], cwd=self.folder, capture_output=True, text=True, stdin=subprocess.DEVNULL)
                if not r.stdout: sys.exit(f"AnTT gave no answer:\n{r.stderr[:3000]}")
                said = {d["name"]: d for d in json.loads(r.stdout)["declarations"]}
                if "shut" not in said or said["shut"]["status"] != "admitted": sys.exit("`shut` is not accepted")
                for n in range(len(part)):
                    d = said[f"meant{n}"]; odd = [e for e in d["errors"] if e["kind"] != "TypeMismatch"]
                    if odd and proof == "refl": sys.exit(f"AnTT does not take {part[n]}:\n{str(odd)[:3000]}")
                    out[part[n]] = d["status"] == "admitted"
        return [out[x] for x in lines]


def elements(s):
    """The elements of a printed list, which ends with []."""
    out, depth, now, k = [], 0, [], 0
    for w in re.findall(r'"(?:[^"\\]|\\.)*"|[()\[\]{}]|∷|[^"()\[\]{}∷]+', s):
        depth += (w in "([{") - (w in ")]}") if len(w) == 1 else 0
        if w == "∷" and depth == 0: out.append("".join(now).strip()); now = []
        else: now.append(w)
    return out


def line(i, **d):
    d = {"named": "[]", "constant_too": "false", "spelled": "[]", "hinted_by": "no_hint", "manner": "as_it_is", **d}
    return "a_line always (record { " + "; ".join(f"{k} = {v}" for k, v in d.items()) + f" }}) {i}"


def decorations():
    """What can stand around an instruction, as the fields of Decoration; from the definitions, so a new one is there by itself."""
    fields = [c for c, _ in TYPES["Decoration"][1]]
    if fields != DECORATION: sys.exit(f"Decoration has other fields than this knows: {fields}")
    out = []
    for field, t in (("manner", "Manner"), ("hinted_by", "By_policy")):
        out += [(x, {field: x.replace("#", "9")}) for x in samples(t) if x not in ("as_it_is", "no_hint", "too_many", "two_hints")]
    return out + [(x, {"spelled": f"({x} ∷ [])"}) for x in samples("Spelling") if re.search(r"\w+", x)[0] not in OUTSIDE_SPELLINGS]


def in_place(i, number):
    """The same with this number in the place of one of its numbers."""
    for m in re.finditer(r"(?<![\w'])(?<!imm )(?<!reg )\d+(?![\w'])", i) if number != NAME else re.finditer(r"(?<![\w'])\d+(?![\w'])", i): yield i[: m.start()] + str(number) + i[m.end():]


EXPRESSION = "(expression (infixed c_add (whole in_decimal 5 false) (whole in_decimal 3 false)))"


def expressions(asker, operands):
    """A constant expression as an operand: the same for every instruction, so not the matter of one group."""
    left = 0
    tried = [x[2].replace(m[0], EXPRESSION, 1) for _, xs in operands for x in xs[:: max(1, len(xs) // 10)] for m in [re.search(r"\(reg \d+\)", x[2])] if m]
    answers = asker.ask(tried, "covered")
    some = [x for x, a in zip(tried, answers) if a != "true"]
    some = [x for x, no in zip(some, asker.refused(some)) if not no]
    shown = [t for t in map(json.loads, asker.ask(some, "texts")) if not re.search(r"\b(no\.[a-z]|not\.an\.)", t)]
    if shown: print(f"Operands: a constant expression as an operand: {len(shown)} of {len(tried)} samples not read, as {shown[0].split(chr(10))[0]}")
    return bool(shown)


NAME, NO, YES = 2 ** 34, 2 ** 33, 2 ** 33 + 1                    # what stands for the first name of a line, and for the two predicate constants: see Decoration


def main():
    wanted = [a for a in sys.argv[1:] if not a.startswith("-")]; every = "-a" in sys.argv
    unknown = [g for g in wanted if g not in GROUPS]
    if unknown: sys.exit(f"no such group: {unknown}; there are {list(GROUPS)}")
    known = {n for names in GROUPS.values() for n in names.split()} | set(OUTSIDE)
    there = {n for n, *_ in constructors()}; there |= {n.split(".")[0] for n in there}
    if known - there: sys.exit(f"this names constructors that are not in the definitions: {sorted(known - there)}")
    missing, around = 0, decorations()
    with tempfile.TemporaryDirectory() as t:
        asker = Asker(pathlib.Path(t))
        outside, operands = [], []
        for name, wrap, c, args in constructors():
            g = group_of(name)
            if g == "outside": outside.append(name); continue
            if wanted and g not in wanted and g != "no group": continue
            tried = [(i, "", line(i)) for i in instructions(wrap, c, args)]
            if any("(reg " in i for i, _, _ in tried): operands.append((name, tried))
            answers = asker.ask([x[2] for x in tried], "covered")
            tried += [(i, "", line(i)) for i in MORE.get(name, [])]; answers += asker.ask([line(i) for i in MORE.get(name, [])], "covered")
            if "true" not in answers and all(asker.refused([x[2] for x in tried])):       # a number that counts something may have to be a multiple of 8
                tried = [(j, "", line(j)) for i, _, _ in tried for j in in_place(i, 24)]; answers = asker.ask([x[2] for x in tried], "covered")
            spread = tried[:: max(1, len(tried) // AROUND)]
            dressed = [(i, n, line(i, **d)) for i, _, _ in spread for n, d in around]
            put = [(j, "a name", line(j, named="(parameter_plus 0 4 ∷ [])")) for i, _, _ in spread for j in in_place(i, NAME)]
            # A name stands between brackets, or is what mov and cvta take (§6.4.1).
            put = [x for x, s in zip(put, asker.ask([x[2] for x in put], "texts")) if re.search(r"\[\$C[^],]*\]|^(mov|cvta)\S* %\w+, \$C", s)]
            # A predicate constant stands where the text says which of the two it is.
            two = [[(j, "a predicate constant", line(j, constant_too="true")) for j in in_place(i, n)] for i, _, _ in spread for n in (NO, YES)]
            no, yes = [x for xs in two[::2] for x in xs], [x for xs in two[1::2] for x in xs]
            put += [x for x, a, b in zip(no, asker.ask([x[2] for x in no], "texts"), asker.ask([x[2] for x in yes], "texts")) if a != b and str(NO) not in a]
            dressed = list(dict.fromkeys(dressed + put))
            answers += asker.ask([x[2] for x in dressed], "covered")
            tried += dressed
            left = [x for x, a in zip(tried, answers) if a != "true"]
            left = [x for x, no in zip(left, asker.refused([x[2] for x in left])) if not no]
            shown = [json.loads(x) for x in asker.ask([x[2] for x in left], "texts")]
            left = [(i, d, s.strip().replace("\n", " ").replace("$C0$", "param0+4")) for (i, d, _), s in zip(left, shown) if not re.search(r"\b(no\.[a-z]|not\.an\.)", s)]
            reasons = [next((why for what, why in NOT_TO_READ if re.search(what, s) or re.search(what, i)), "") for i, _, s in left]
            for why, n in collections.Counter(filter(None, reasons)).items(): print(f"{g}: {name}: {n} forms are not to be read: {why}")
            out = any(reasons); left = [x for x, why in zip(left, reasons) if not why]
            covered = sum(a == "true" for a in answers)
            if g == "no group" and not left: left = [("", "", "a constructor that is in no group: put it into GROUPS")]
            if not covered and not left and not out: print(f"{g}: {name}: never accepted, so nothing was tried"); missing += 1
            if left:
                missing += 1
                key = lambda d, s: (" ".join(x.split()[0] for x in s.split(";") if x.split()), re.sub(r"^\((\w+) .*", r"\1", d))
                names, first = collections.Counter(key(d, s) for _, d, s in left), {}
                for i, d, s in left: first.setdefault(key(d, s), (i, s))
                print(f"{g}: {name}: {len(left)} forms not read, {covered} read")
                for n in list(names)[: None if every else 4]: print(f"    {names[n]:5} {first[n][1]}" + (f"     with: {n[1]}" if n[1] else "") + (f"     {first[n][0]}" if every else ""))
                if len(names) > 4 and not every: print(f"    ... {len(names) - 4} more names")
            sys.stdout.flush()
        if not wanted or "Operands" in wanted: missing += expressions(asker, operands)
    if not wanted: print("outside the lines, so in no group:", ", ".join(outside))
    print("everything is read" if not missing else f"{missing} constructors have forms that are not read")
    sys.exit(1 if missing else 0)


if __name__ == "__main__": main()
