# Moves words between AnTT and the card for the floating-point cases (src/FloatProbe.antt). It judges none: AnTT does.
# usage: verdict.py split DIR         reads DIR/text.json, DIR/facts.nf and DIR/inputs.nf; writes the files for probe.c, and checks the numbers
#        verdict.py give DIR          reads DIR/got.txt; writes DIR/got.antt, the card's words as AnTT text
#        verdict.py judged DIR NF     counts the verdicts that AnTT printed
#        verdict.py wrong DIR NF      writes DIR/wrong.antt: the words of one case with a wrong one put in, for AnTT to refuse
#        verdict.py refused DIR NF    exits 0 only if AnTT refused just those threads
import json, re, struct, sys
from fractions import Fraction as Q

def numbers(path):
    return [int(x) for x in re.findall(r"\d+", open(path).read())]

# The formats of sets 0 to 3: width and bits of the fraction.
FORMATS = [(32, 23), (64, 52), (16, 10), (16, 7)]

def check_set(s, quads):
    """Every number that must be in a set is there."""
    w, m = FORMATS[s]
    e = w - 1 - m
    bias, inf, sign, least = (1 << (e - 1)) - 1, ((1 << e) - 1) << m, 1 << (w - 1), 1 << m
    one = bias << m
    low = [tuple(x % (1 << w) for x in q[:3]) for q in quads]
    firsts = {q[0] for q in low}
    pairs = {q[:2] for q in low}
    def size(c):
        ex, fr = c >> m, c % least
        return Q(fr if ex == 0 else (least + fr) << (ex - 1), 1 << (bias + m - 1))
    lacking = []
    def want(what, ok):
        if not ok: lacking.append(what)
    for what, c in [("zero", 0), ("smallest subnormal", 1), ("largest subnormal", least - 1), ("smallest normal", least),
                    ("its neighbour", least + 1), ("below 1", one - 1), ("1", one), ("above 1", one + 1), ("largest number", inf - 1),
                    ("infinity", inf), ("quiet NaN", inf | least >> 1), ("signalling NaN", inf + 1)]:
        for d in (0, sign): want(f"{'-' if d else ''}{what}", c | d in firsts)
    want("x and -x", any(a == b ^ sign and a & ~sign for a, b in pairs))
    half = next(c for c in range(0, inf, least) if size(c) == Q(1, 1 << (m + 1)))
    want("a sum halfway", (one, half) in pairs and (one + 1, half) in pairs)
    want("a product halfway", (3, one - least) in pairs)
    want("a product below the smallest normal", (one - 1, least) in pairs)
    want("a sum below the smallest normal", (least + 1, least | sign) in pairs)
    finite = [size(c & ~sign) for c in firsts if c & ~sign < inf]
    for v in (Q(330), Q(100), Q(22, 7)):
        want(f"an angle near {float(v)}", any(abs(x - v) <= v / 100 for x in finite))
    signed = {(-1 if c & sign else 1) * size(c & ~sign) for c in firsts if c & ~sign < inf}
    for n in (7, 8, 15, 16, 31, 32, 63, 64):
        if n <= bias:
            for v in (Q(2) ** n, -Q(2) ** n): want(f"{'-' if v < 0 else ''}2^{n}", v in signed)
    for v in (Q(1, 2), Q(3, 2), Q(5, 2), -Q(1, 2), -Q(3, 2)):
        want(f"{float(v)}", v in signed)
    if lacking: sys.exit(f"INPUTS: set {s} lacks {lacking}")

def read_inputs(path):
    words, out, i = numbers(path), [], 0
    for _ in range(6):
        n = words[i]; i += 1
        out.append([[words[i + 8 * t + 2 * k] | words[i + 8 * t + 2 * k + 1] << 32 for k in range(4)] for t in range(n)])
        i += 8 * n
    assert i == len(words), "inputs: words are left over"
    return out

def info(d):
    return json.load(open(f"{d}/split.json"))

def card_words(d):
    """For each case, the words of its places, thread by thread."""
    got, at, out = numbers(f"{d}/got.txt"), 0, []
    for case in info(d):
        rows = []
        for t in range(case["threads"]):
            rows.append(got[at:at + 2 * case["places"]])
            at += 32
        out.append(rows)
    assert at == len(got), "got: the number of words is not right"
    return out

def literal(name, words):
    lines = [" ∷ ".join(map(str, words[i:i + 32])) for i in range(0, len(words), 32)]
    return f"{name} : List ℕ\n{name} =\n  " + " ∷\n  ".join(lines + ["[]"]) + "\n"

def verdicts(d, path, cases):
    """For each of the cases, for each thread: its code and, for code 2, the words that the definitions give."""
    words, i, out = numbers(path), 0, []
    for case in cases:
        rows = []
        for _ in range(case["threads"]):
            code = words[i]; i += 1
            ours = []
            if code == 2:
                ours = words[i:i + 2 * case["places"]]; i += 2 * case["places"]
            rows.append((code, ours))
        out.append(rows)
    assert i == len(words), "verdicts: words are left over"
    return out

mode, d = sys.argv[1], sys.argv[2]
if mode == "split":
    given = read_inputs(f"{d}/inputs.nf")
    for s, quads in enumerate(given[:4]): check_set(s, quads)
    parts = re.split(r"^//@case (.*)\n", json.loads(open(f"{d}/text.json").read()), flags=re.M)[1:]
    names, facts = parts[0::2], numbers(f"{d}/facts.nf")
    if not names or len(facts) != 2 * len(names): sys.exit("no cases, or not the facts of each")
    with open(f"{d}/inputs.txt", "w") as f:
        for quads in given:
            print(len(quads), file=f)
            for q in quads: print(*[w for x in q for w in (x & 0xffffffff, x >> 32)], file=f)
    with open(f"{d}/cases.txt", "w") as f:
        for i, text in enumerate(parts[1::2]):
            open(f"{d}/{i}.ptx", "w").write(text)
            print(f"{i}.ptx", facts[2 * i], 0, file=f)
    json.dump([{"name": n, "set": facts[2 * i], "places": facts[2 * i + 1], "threads": len(given[facts[2 * i]])} for i, n in enumerate(names)],
              open(f"{d}/split.json", "w"))
elif mode == "give":
    words = card_words(d)
    with open(f"{d}/got.antt", "w") as f:
        f.write("\n")
        for i, rows in enumerate(words): f.write(literal(f"got{i}", [w for r in rows for w in r]))
        f.write("got : List (List ℕ)\ngot = " + " ∷ ".join([f"got{i}" for i in range(len(words))] + ["[]"]) + "\n")
        f.write("pub verdicts : List ℕ\nverdicts = verdict_of got\n")
elif mode == "judged":
    cases = info(d)
    wrong, given = 0, read_inputs(f"{d}/inputs.nf")
    cards = card_words(d)
    for case, rows, card in zip(cases, verdicts(d, sys.argv[3], cases), cards):
        count = [sum(code == k for code, _ in rows) for k in range(4)]
        line = f"  {case['name']}: {count[1] + count[3]} inputs compared ({count[3]} with several allowed), {count[0]} left out, {count[2]} differ"
        if count[2]:
            t = next(t for t, (code, _) in enumerate(rows) if code == 2)
            line += f"; first thread {t}: a b c = {[hex(x) for x in given[case['set']][t][:3]]}, the card has {card[t]}, the definitions {rows[t][1]}"
        if count[1] + count[3] == 0: line += "; NOTHING COMPARED"
        print(line)
        wrong += count[2] > 0 or count[1] + count[3] == 0
    print(f"  {len(cases)} instructions, {wrong} with a difference")
    sys.exit(1 if wrong else 0)
elif mode == "wrong":
    cases = info(d)
    rows = verdicts(d, sys.argv[3], cases)
    kinds = lambda r: {code for code, _ in r}
    # A case with a thread of each kind that the family has.
    i = max(range(len(cases)), key=lambda i: len(kinds(rows[i]) & {1, 3}))
    words = [list(r) for r in card_words(d)[i]]
    put = []
    for kind in (1, 3):
        # Of those with several allowed, the thread whose word is largest without its sign: 0 is then far from what is allowed.
        mask = 0x7fff if "f16" in cases[i]["name"] else 0x7fffffff
        those = [t for t, (code, _) in enumerate(rows[i]) if code == kind]
        if not those: continue
        t = those[0] if kind == 1 else max(those, key=lambda t: words[t][0] & mask)
        # Where one word is right, one bit of it is changed. Where several are allowed, which are NaNs, or a narrow range: 0, or all but 0.
        words[t][0] = words[t][0] ^ 1 if kind == 1 else (0 if words[t][0] != 0 else 0x3f800000)
        put.append(t)
    if not put: sys.exit("WRONG WORD: no thread to put it in")
    with open(f"{d}/wrong.antt", "w") as f:
        f.write("\n" + literal("got0", [w for r in words for w in r]))
        f.write(f"pub verdicts : List ℕ\nverdicts = judged (case_at {i} cases) (got0 ∷ [])\n")
    json.dump({"case": i, "threads": put}, open(f"{d}/wrong.json", "w"))
elif mode == "refused":
    w = json.load(open(f"{d}/wrong.json"))
    rows = verdicts(d, sys.argv[3], [info(d)[w["case"]]])[0]
    seen = [t for t, (code, _) in enumerate(rows) if code == 2]
    if seen != sorted(w["threads"]): sys.exit(f"  A WRONG WORD FROM THE CARD IS NOT REFUSED: put in threads {w['threads']}, refused {seen[:8]}")
    print(f"  {len(seen)} planted wrong words from the card refused, in {info(d)[w['case']]['name']}")
else:
    sys.exit("usage")
