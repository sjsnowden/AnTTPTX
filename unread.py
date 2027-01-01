#!/usr/bin/env python3
# Which instructions are printed but not yet read back: exits 0 only if there is none.
# usage: unread.py [-a] [GROUP ...]     without a GROUP: all. -a: every name, not only the first ones.
# The reader (src/Read) and the theorem that it undoes the printer (src/Print/Opened/Pieces/Said/RoundTrip.antt) have a file for each group of
# instructions. This takes the constructors of `Instr`, and of every type below it, from the definitions, makes instructions of them in every form, and
# has AnTT compute for each whether the theorem covers its line (`can_line`). What is not covered is listed, unless the definitions refuse it
# whatever the launch and the registers are (its meaning is `wrong`) or the printer has no text for it. Where AnTT does not see that by computing, a proof
# can stand in src/Meaningless.antt; that is better than an entry in NOT_TO_READ, which nothing checks. Then it does the same with everything that can
# stand around an instruction: marks, cache operators, a policy, other names, predicate constants, an address with a name; and with every two of these
# together that the instruction takes one at a time. (`decoration_fits` asks each of the instruction alone, so what is refused alone is refused in company.)
# So it sees a constructor that is new, and one that no group has yet is listed under "no group"; and it sees a decoration that the definitions take
# and the reader does not.
# It tries numbers and registers only as samples. If there are more than FULL forms of a constructor, it tries those that differ from a plain one in
# at most two places. A constructor of which no sample is acceptable is listed as "never accepted": there the samples may be at fault.
# NOT_TO_READ has the texts that no reader may take, each with its reason. They are counted in the output, and do not make the exit code 1. So are the
# forms for which the printer has no text although their form alone does not refuse them: a kernel with one of these has no text to read.
# The constructors are examined side by side, and what they ask is put to AnTT together, for most of the time goes into starting it: the output comes late.
# ANTT names another AnTT program, JOBS how many of them run at a time (2), each with one thread.
import collections, concurrent.futures, itertools, json, os, pathlib, queue, re, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
ANTT = os.environ.get("ANTT", str(HERE / "../rattle/rattle/build/cargo/release/antt"))
FULL, AROUND = 65000, 120
JOBS = int(os.environ.get("JOBS", "2"))
BATCH = {"covered": 6000, "texts": 6000, "fits": 6000, "nothing": 6000, "refused": 3000}         # lines in one run of AnTT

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
                " async.red_to_peer async.try_cancel async.is_cancelled async.first_cancelled async.first_cancelled_all async.first_cancelled_two async.first_cancelled_four"
                " async.set_registers",
    "Multimem": "async.multimem",
    "Wide": "load128 store128 atom128",
    "Shorts": "sh byte",
    "Fences": "store_zeros fence membar_at prefetch applypriority alloca stacksave stackrestore misc",
    "Halves": "fp.loosely fp.extreme fp.extreme3 fp.approx fp.adiv fp.fused_relu fp.fused_oob fp.fset fp.fsetp fp.fsetp2 fp.iset fp.fslct fp.fcvt_to_whole fp.fcvt_from_whole fp.fcvt_from_number"
              " fp.fcvt fp.mixed fp.mixed_fma fp.fcvt_narrow fp.fcvt_pair fp.fcvt_rs fp.fcvt_tf32 fp.fcvt_small fp.fcvt_small_from fp.fcvt_large fp.fcvt_rs4"
              " fp.alt_add fp.alt_mul fp.alt_fma fp.alt_add_loosely fp.alt_mul_loosely fp.alt_fma_usual",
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
    (r"^red\S*\.(exch|cas)\b", "red has no .exch and no .cas (§9.7.15.6)"),
    (r"^(atom|red)\S*\.(inc|dec)\S*\.u64\b", ".inc and .dec are only for .u32 (§9.7.15.5, .6)"),
    (r"^applypriority\.(shared|local|const|param)", "applypriority is for .global and generic addresses (§9.7.10.17)"),
    (r"^prefetch\.(shared|(const|param)(::\w+)?(?!\S*\.tensormap))\b", "prefetch is for .global, .local and generic addresses, and with .tensormap for .const and .param (§9.7.10.16)"),
    (r"^prefetch\.local\.L(1::|2::)", "prefetch with a size or a priority is for .global and, with a size, generic addresses (§9.7.10.16)"),
    (r"^isspacep ", "isspacep has to name a space (§9.7.10.22)"),
    (r"^\(atom \S+ (?!a_cas).* \((?!imm 0\)\)$)[^()]*\)\)$", "an `atom` has a second operand only with .cas; it is read back with 0 there"),
    (r"^\(carry sub_c false false ", "a `carry` that neither reads nor sets the carry has the text of the plain sub, which is read as that; the two do not do the same in every state"),
]
PLAIN = {"Space": "global", "Item": "(item (k32 sgn) in32)", "Location": "(at_register w64 # #)", "Kind": "(k32 uns)", "Held": "in32", "Found ℕ in a list": "(found #)"}


def far_forms(loading):
    """Loads and stores that more than two choices make: 128 bits, and registers of the size of the type, each with every address, space, order and hint. Without those
    that are the text of another instruction, which is what the reader takes them for. A generic access is `wrong` only once it is known where the address lies, which
    `refused` cannot show; so of these there are only those that global memory has, and that need not say .global."""
    def generic_too(route, order, c, q, f):
        weak, hinted = order in ("how_unsaid", "how_weak"), (c, q, f) != ("missing", "missing", "no_more")
        if c[7:-1] in ("c_wb", "c_wt") if loading else c[7:-1] in ("c_ca", "c_lu", "c_cv"): return False
        if route == "not_coherent" or ("m_acquire" if not loading else "m_release") in order: return False
        if route in ("uniformly", "readonly_proxy"): return order == "how_unsaid" and not hinted
        if route == "unified_place": return weak
        if "m_volatile" in order: return not hinted or (c, q) == ("missing", "missing")
        return weak or not hinted or "how_marked" in order and (c == "missing" or c[7:-1] in ("c_evict_last", "c_no_allocate"))
    orders = ["how_unsaid", "how_weak", "(how_mmio false)", "(how_mmio true)", "(how_marked m_volatile)", "(how_marked (m_relaxed s_cta))", "(how_marked (m_acquire s_gpu))", "(how_marked (m_release s_sys))"]
    hints = [("missing", "missing", "no_more")] + [(f"(found {c})", "missing", "no_more") for c in "c_ca c_cg c_cs c_lu c_cv c_wb c_wt c_evict_last c_no_allocate".split()]
    hints += [("missing", "(found 6)", "no_more"), ("(found c_ca)", "(found 6)", "no_more"), ("(found c_wt)", "(found 6)", "no_more")] + [("missing", "missing", "l2_64"), ("missing", "(found 6)", "l2_256")] * loading
    for o, (c, q, f), s, a in itertools.product(orders, hints, "global shared shared_cluster local constant parameter generic".split(), ["(at_register w64 1 16)", "(at_register w32 1 16)", "(at_number 64)"]):
        fits = lambda r: s != "generic" or generic_too(r, o, c, q, f)
        h = f"(record {{ operator = {c}; l2 = missing; policy = {q}; further = {f} }})"
        own = a == ("(at_register w32 1 16)" if s.startswith("shared") else "(at_register w64 1 16)")
        if loading:
            for r in "plainly not_coherent uniformly readonly_proxy unified_place".split():
                if fits(r) and not (own and r == "plainly" and (o, c, q, f) == ("how_unsaid", "missing", "missing", "no_more")): yield f"(memory (move_in {r} {o} {h} {s} item128 (found 2 ∷ found 3 ∷ []) {a}))"
            if not fits("plainly"): continue
            if not own: yield f"(memory (move_in plainly {o} {h} {s} (item (k32 uns) in32) (found 2 ∷ []) {a}))"
            yield f"(memory (move_in plainly {o} {h} {s} (item (k32 uns) in64) (found 2 ∷ []) {a}))"
        elif fits("plainly"):
            if not (own and (o, c, q) == ("how_unsaid", "missing", "missing")): yield f"(memory (move_out {o} {h} {s} item128 {a} (found (reg 2) ∷ found (reg 3) ∷ [])))"
            if not own: yield f"(memory (move_out {o} {h} {s} (item (k32 uns) in32) {a} (found (reg 2) ∷ [])))"
            yield f"(memory (move_out {o} {h} {s} (item (k32 uns) in64) {a} (found (reg 2) ∷ [])))"


# Samples of what wants so many registers that none of those made here is acceptable; and of what takes more choices together than are made here.
MORE = {
    "memory.move_in": list(far_forms(True)),
    "memory.move_out": list(far_forms(False)),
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
    # An `atom` other than .cas has no second operand in its text, and comes back with 0 there: with 0 it has to be read.
    if c == "atom": out.update(dict.fromkeys(re.sub(r"\((imm|reg) \d+\)\)$", "(imm 0))", x) for x in list(out) if "a_cas" not in x))
    return list(out)


HEAD = """from isa.Print.Opened.Pieces.Said.RoundTrip use can_line, reading
from isa.Print.Opened.Pieces use Kernel_around
from isa.Print use shown
from isa.Meaningless use means_nothing, means_nothing_so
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

-- Whether the instruction takes what stands around it.
fits : Launch → Local → List Line → List Bool
fits L l [] = []
fits L l (a_line g d i ∷ ls) = decoration_fits L l (seen_through L d l) d i ∷ fits L l ls

-- What src/Meaningless.antt has to prove of the forms that are left out for its sake.
sure : (L : Launch) (b t : ℕ) (l : Local) (x : Line) → means_nothing x ≡ true → line_meaning L b t l (found x) ≡ wrong
sure = means_nothing_so

nothing : List Line → List Bool
nothing [] = []
nothing (l ∷ ls) = means_nothing l ∷ nothing ls

texts : List Line → List String
texts [] = []
texts (l ∷ ls) = shown l ∷ texts ls

"""
LIMITS = ["prlimit", "--as=8000000000", "timeout", "300"]
OWN = ["Width", "Want", "wrong", "Launch", "Local", "Line", "a_line", "decorated_meaning", "decoration_fits", "seen_through", "line_meaning", "found", "always", "w32", "w64"]


class Asker:
    """Puts questions about lines to AnTT, JOBS runs at a time, each in a project of its own."""
    def __init__(self, folder):
        mounts = {k: str((HERE / v).resolve()) for k, v in json.loads((HERE / "antt-project.json").read_text())["mounts"].items()}
        self.free, self.pool, self.tried = queue.Queue(), concurrent.futures.ThreadPoolExecutor(JOBS), 0
        for n in range(JOBS):
            f = folder / str(n); (f / "src").mkdir(parents=True); self.free.put(f)
            (f / "src/Lib.antt").write_text("mod Asked\n")
            (f / "antt-project.json").write_text(json.dumps({"name": "asked", "mounts": {**mounts, "isa": str(HERE)}, "native-extensions": ["nat", "char", "string"]}))

    def run(self, lines, s, *command):
        by = collections.defaultdict(list); by["Ptx"] += OWN
        for w in sorted({w for l in lines for w in re.findall(r"[A-Za-z_][\w']*", re.sub(r"(\w+) =", "", l))}):
            if w in HOME and w not in OWN: by[HOME[w]].append(w)
        f = self.free.get()
        try:
            (f / "src/Asked.antt").write_text(HEAD % "".join(f"from isa.{m} use {', '.join(v)}\n" for m, v in by.items()) + s)
            r = subprocess.run(LIMITS + [ANTT, *command], cwd=f, capture_output=True, text=True, stdin=subprocess.DEVNULL)
            if r.returncode == 1 and not r.stdout: r.stderr += subprocess.run(LIMITS + [ANTT, "check", "src/Asked.antt"], cwd=f, capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout
            return r
        finally: self.free.put(f)

    def listed(self, question, lines):
        """What `question` gives for each line, or a shorter answer if AnTT could not tell."""
        kind, call = {"covered": ("List Bool", "covered"), "texts": ("List String", "texts"), "nothing": ("List Bool", "nothing"), "fits": ("Launch → Local → List Bool", "λ L l. fits L l")}[question]
        r = self.run(lines, f"asked : {kind}\nasked = {call} (" + "\n  ∷ ".join(lines + ["[]"]) + ")\n", "nf", "--whole", "-j", "1", "src/Asked.antt", "asked")
        return r, elements(re.sub(r"^\s*\(?λ[^.]*\.", "", r.stdout) if question == "fits" else r.stdout)

    def proved(self, proof, lines):
        """For each line, whether this proves that its meaning is `wrong`."""
        r = self.run(lines, "".join(f"meant{n} : (L : Launch) (b t : ℕ) (l : Local) → what L b t l ({x}) ≡ wrong\nmeant{n} L b t l = {proof}\n\n" for n, x in enumerate(lines)),
            "report", "--no-advice", "src/Asked.antt")
        if not r.stdout: return r, []
        said = {d["name"]: d for d in json.loads(r.stdout)["declarations"]}
        for d in ("shut", "sure"):
            if d not in said or said[d]["status"] != "admitted": raise RuntimeError(f"`{d}` is not accepted")
        for n, x in enumerate(lines):
            odd = [e for e in said[f"meant{n}"]["errors"] if e["kind"] != "TypeMismatch"]
            if odd and proof == "refl": sys.exit(f"AnTT does not take {x}:\n{str(odd)[:3000]}")
        return r, [said[f"meant{n}"]["status"] == "admitted" for n in range(len(lines))]

    def answers(self, question, lines):
        r, got = self.proved(question[1], lines) if isinstance(question, tuple) else self.listed(question, lines)
        if len(got) == len(lines): return got
        if r.returncode in (3, 124, -9, 137) and len(lines) > 1:            # a limit: half of them at a time
            k = len(lines) // 2
            return self.answers(question, lines[:k]) + self.answers(question, lines[k:])
        raise RuntimeError(f"AnTT gave no answer to {question} ({len(got)} of {len(lines)}):\n{(r.stderr + r.stdout)[:3000]}")

    def ask(self, question, lines):
        """A dictionary."""
        lines, n = list(dict.fromkeys(lines)), BATCH["refused" if isinstance(question, tuple) else question]
        parts = [lines[k: k + n] for k in range(0, len(lines), n)]
        out = {}
        for part, got in zip(parts, self.pool.map(lambda part: self.answers(question, part), parts)): out.update(zip(part, got))
        return out

    def refused(self, lines):
        """Whether its form alone refuses it, whatever the launch and the registers are: what stands around it does not fit, or src/Meaningless.antt
        has a proof that its meaning is `wrong`, or AnTT finds one here. The meaning may first ask for something of the launch, such as where an address lies, and be `wrong` either way (`shut`, up to twice)."""
        out = {x: False for x in lines}
        for x, fit in self.ask("fits", [x for x in out if not x.startswith(UNDECORATED)]).items(): out[x] = fit == "false"
        left = [x for x in out if not out[x]]
        if left: self.ask(("refused", "refl"), left[:1])                  # accepts `sure`, or ends here
        for x, no in self.ask("nothing", left).items(): out[x] = no == "true"
        for proof in ("refl", "shut _ _ _ refl refl", "shut _ _ _ refl (shut _ _ _ refl refl)", "shut _ _ _ (shut _ _ _ refl refl) refl"):
            out.update(self.ask(("refused", proof), [x for x in out if not out[x]]))
        return out

    def all_of(self, question, lines):
        if question == "covered": self.tried += len(set(lines))
        if question == "refused": return self.refused(lines)
        got = self.ask(question, lines)
        return {x: json.loads(a) for x, a in got.items()} if question == "texts" else {x: a == "true" for x, a in got.items()}


def side_by_side(asker, jobs):
    """Runs generators that yield (question, lines) and are sent a dictionary of answers. What all of them ask is put to AnTT together. Yields each result, in order."""
    waits, done, shown = {}, {}, 0
    def step(n, answer):
        try: waits[n] = jobs[n].send(answer)
        except StopIteration as e: done[n] = e.value; waits.pop(n, None)
    for n in range(len(jobs)): step(n, None)
    while shown < len(jobs):
        while shown in done: yield done.pop(shown); shown += 1
        for question in ("covered", "texts", "refused"):
            those = [n for n, (q, _) in waits.items() if q == question]
            if not those: continue
            got = asker.all_of(question, [x for n in those for x in waits[n][1]])
            for n in those: step(n, {x: got[x] for x in waits[n][1]})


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


UNDECORATED = line("")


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


NO_TEXT = r"\b(no\.[a-z]|not\.an\.)|^marked\b"
NAME, NO, YES = 2 ** 34, 2 ** 33, 2 ** 33 + 1                    # what stands for the first name of a line, and for the two predicate constants: see Decoration


def first_line(s): return s.strip().replace("\n", " ").replace("$C0$", "param0+4")


def no_text(who, left, text):
    """Of forms that are not refused, those that have a text. The others are counted."""
    none = [x for x in left if re.search(NO_TEXT, text[x[2]])]
    said = [f"{who}: {len(none)} forms that are not refused have no text, as {none[0][0]}" + (f"     with: {none[0][1]}" if none[0][1] else "")] if none else []
    return [x for x in left if x not in set(none)], said


def expressions(operands):
    """A constant expression as an operand: the same for every instruction, so not the matter of one group."""
    tried = [(x, "", x.replace(m[0], EXPRESSION, 1)) for xs in operands for x in xs[:: max(1, len(xs) // 20)] for m in [re.search(r"\(reg \d+\)", x)] if m]
    covered = yield "covered", [x[2] for x in tried]
    some = [x for x in tried if not covered[x[2]]]
    refused = yield "refused", [x[2] for x in some]
    some = [x for x in some if not refused[x[2]]]
    text = yield "texts", [x[2] for x in some]
    some, said = no_text("Operands: a constant expression as an operand", some, text)
    # What is not to be read with a register there is not with a constant: the same reasons, asked of the instruction with the register and of the text.
    why = {x: next((w for what, w in NOT_TO_READ if re.search(what, re.sub(r"^a_line always \(record \{.*?\}\) ", "", x[0])) or re.search(what, first_line(text[x[2]]))), "") for x in some}
    for w, n in collections.Counter(filter(None, why.values())).items(): said.append(f"Operands: a constant expression as an operand: {n} samples are not to be read: {w}")
    some = [x for x in some if not why[x]]
    if some: said.append(f"Operands: a constant expression as an operand: {len(some)} of {len(tried)} samples not read, as {text[some[0][2]].split(chr(10))[0]}")
    return bool(some), said


def spread(xs): return xs[:: max(1, len(xs) // AROUND)]


def examined(name, g, tried, around, every):
    """One constructor, of which `tried` has the plain forms: whether something is missing, and what to print."""
    plain = [(i, "", line(i)) for i in tried]
    covered = yield "covered", [x[2] for x in plain]
    plain += [(i, "", line(i)) for i in MORE.get(name, [])]; covered |= yield "covered", [line(i) for i in MORE.get(name, [])]
    refused = yield "refused", [x[2] for x in plain if not covered[x[2]]]
    if all(refused.get(x[2]) for x in plain):                             # a number that counts something may have to be a multiple of 8
        plain = [(j, "", line(j)) for i, _, _ in plain for j in in_place(i, 24)]; covered = yield "covered", [x[2] for x in plain]
        refused = yield "refused", [x[2] for x in plain if not covered[x[2]]]
    # What stands around: samples of all forms, and of those that are not refused, nor left out by NOT_TO_READ.
    good = [i for i, _, x in plain if not refused.get(x) and not any(re.search(what, i) for what, _ in NOT_TO_READ)]
    some = list(dict.fromkeys(spread([i for i, _, _ in plain]) + spread(good)))
    alone = [(i, n, line(i, **d), i, d) for i in some for n, d in around]
    named = [(j, "a name", line(j, **BY_NAME), i, BY_NAME) for i in some for j in in_place(i, NAME)]
    # A predicate constant stands where the text says which of the two it is.
    two = [[(j, "a predicate constant", line(j, **CONSTANT), i, CONSTANT) for j in in_place(i, n)] for i in some for n in (NO, YES)]
    no, yes = [x for xs in two[::2] for x in xs], [x for xs in two[1::2] for x in xs]
    text = yield "texts", [x[2] for x in named + no + yes]
    # A name stands between brackets, or is what mov and cvta take (§6.4.1).
    in_text = lambda x: re.search(r"\[\$C[^],]*\]|^(mov|cvta)\S* %\w+, \$C", text[x[2]])
    elsewhere = [x for x in named if "$C" in text[x[2]] and not in_text(x)]
    alone += [x for x in named if in_text(x)] + [x for x, y in zip(no, yes) if text[x[2]] != text[y[2]] and str(NO) not in text[x[2]]]
    covered |= yield "covered", [x[2] for x in alone]
    refused |= yield "refused", [x[2] for x in alone + elsewhere if not covered.get(x[2])]
    # Every two that it takes alone. A name and a predicate constant stand inside the instruction, the others around it.
    taken = collections.defaultdict(list)
    for x in alone:
        if covered[x[2]] or not refused[x[2]]: taken[x[3]].append(x)
    both = []
    for xs in taken.values():
        for x, y in itertools.permutations(xs, 2):
            if "spelled" in x[4] and "spelled" in y[4]: d = {"spelled": x[4]["spelled"].replace("[]", y[4]["spelled"].strip("()"))}
            elif set(x[4]) == set(y[4]) or y[0] != y[3] or (x[0] == x[3] and around_at(x) > around_at(y)): continue
            else: d = {**x[4], **y[4]}
            both.append((x[0], f"{x[1]} + {y[1]}", line(x[0], **d)))
    dressed = list(dict.fromkeys([x[:3] for x in alone] + both))
    covered |= yield "covered", [x[2] for x in both]
    refused |= yield "refused", [x[2] for x in both if not covered[x[2]]]
    everything = plain + dressed
    left = [x for x in everything if not covered[x[2]] and not refused[x[2]]]
    text = yield "texts", [x[2] for x in left]
    left, said = no_text(f"{g}: {name}", left, text)
    elsewhere = [x for x in elsewhere if not refused.get(x[2])]
    if elsewhere: said.append(f"{g}: {name}: {len(elsewhere)} forms are left out: their name stands where the text has no address, as {elsewhere[0][0]}")
    left = [(i, d, first_line(text[x])) for i, d, x in left]
    reasons = [next((why for what, why in NOT_TO_READ if re.search(what, s) or re.search(what, i)), "") for i, _, s in left]
    for why, n in collections.Counter(filter(None, reasons)).items():
        said.append(f"{g}: {name}: {n} forms are not to be read: {why}")
        if every: said += [f"          {s}" + (f"     with: {d}" if d else "") + f"     {i}" for (i, d, s), w in zip(left, reasons) if w == why][:8]
    out = any(reasons); left = [x for x, why in zip(left, reasons) if not why]
    count = sum(covered[x[2]] for x in everything)
    if g == "no group" and not left: left = [("", "", "a constructor that is in no group: put it into GROUPS")]
    if not count and not left and not out: return True, said + [f"{g}: {name}: never accepted, so nothing was tried"]
    if left:
        key = lambda d, s: (" ".join(x.split()[0] for x in s.split(";") if x.split()), " + ".join(re.sub(r"^\((\w+) .*", r"\1", x) for x in d.split(" + ")))
        names, first = collections.Counter(key(d, s) for _, d, s in left), {}
        for i, d, s in left: first.setdefault(key(d, s), (i, s))
        said.append(f"{g}: {name}: {len(left)} forms not read, {count} read")
        said += [f"    {names[n]:5} {first[n][1]}" + (f"     with: {n[1]}" if n[1] else "") + (f"     {first[n][0]}" if every else "") for n in list(names)[: None if every else 4]]
        if len(names) > 4 and not every: said.append(f"    ... {len(names) - 4} more names")
    return bool(left), said


BY_NAME, CONSTANT = {"named": "(parameter_plus 0 4 ∷ [])"}, {"constant_too": "true"}


def around_at(x): return DECORATION.index(next(iter(x[4])))


def main():
    wanted = [a for a in sys.argv[1:] if not a.startswith("-")]; every = "-a" in sys.argv
    unknown = [g for g in wanted if g not in GROUPS]
    if unknown: sys.exit(f"no such group: {unknown}; there are {list(GROUPS)}")
    known = {n for names in GROUPS.values() for n in names.split()} | set(OUTSIDE)
    there = {n for n, *_ in constructors()}; there |= {n.split(".")[0] for n in there}
    if known - there: sys.exit(f"this names constructors that are not in the definitions: {sorted(known - there)}")
    missing, around, outside, operands, jobs = 0, decorations(), [], [], []
    for name, wrap, c, args in constructors():
        g = group_of(name)
        if g == "outside": outside.append(name); continue
        here = not wanted or g in wanted or g == "no group"
        if not here and "Operands" not in wanted: continue
        tried = instructions(wrap, c, args)
        if any("(reg " in i for i in tried): operands.append([line(i) for i in tried])      # of every group: a constant can stand in any instruction
        if not here: continue
        jobs.append(examined(name, g, tried, around, every))
    if not wanted or "Operands" in wanted: jobs.append(expressions(operands))
    with tempfile.TemporaryDirectory() as t:
        asker = Asker(pathlib.Path(t))
        try:
            for bad, said in side_by_side(asker, jobs):
                missing += bad
                for x in said: print(x, flush=True)
        except RuntimeError as e: sys.exit(str(e))
    if not wanted: print("outside the lines, so in no group:", ", ".join(outside))
    print(f"{asker.tried} lines tried")
    if not asker.tried: sys.exit("nothing was tried")
    print("everything is read" if not missing else f"{missing} constructors have forms that are not read")
    sys.exit(1 if missing else 0)


if __name__ == "__main__": main()
