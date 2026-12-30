# Splits what src/Probe.antt printed into files for probe.c, and compares what the card wrote with what AnTT expects.
# usage: compare.py split DIR          reads DIR/text.json, DIR/wanted.txt and DIR/inputs.nf
#        compare.py compare DIR GOT    reads DIR/wanted.txt and the card's words in GOT
import json, re, sys

M32, M64 = 2 ** 32 - 1, 2 ** 64 - 1
SPECIAL = [0, 1, 2 ** 31 - 1, 2 ** 31, M32]
SPECIAL64 = SPECIAL + [2 ** 63 - 1, 2 ** 63, M64]
AMOUNTS = [0, 1, 31, 32, 33, 63, 64, 65]
# Instructions whose operands are amounts, fields or places must take sets 2 and 3.
PLACES = re.compile(r"(shl|shr|shf|bfe|bfi|bfind|fns|bmsk|szext|prmt)\b")

def numbers(path):
    return [int(x) for x in re.findall(r"\d+", open(path).read())]

def sets(path):
    words, out, i = numbers(path), [], 0
    for _ in range(7):
        n = words[i]; i += 1
        out.append([[words[i + 8 * t + 2 * k] | words[i + 8 * t + 2 * k + 1] << 32 for k in range(4)] for t in range(n)])
        i += 8 * n
    assert i == len(words), "inputs: words are left over"
    for s, quads in enumerate(out):
        if len(quads) < 16: sys.exit(f"INPUTS: set {s} has {len(quads)} combinations")
        everything = {x for q in quads for x in q}
        missing = [x for x in (SPECIAL64 if s % 2 else SPECIAL) if x not in everything]
        if s in (2, 3): missing += [a for a in AMOUNTS if a not in {q[1] for q in quads}]
        if missing: sys.exit(f"INPUTS: set {s} lacks {missing}")
        if s >= 4 and len(quads) != (64 if s < 6 else 256): sys.exit(f"INPUTS: set {s} is for full warps, set 6 for warpgroups, and has {len(quads)} threads")
    return out

def cases(path, names, given):
    words, i, out = numbers(path), 0, []
    for name in names:
        if name.startswith("chain "):
            # The word before all threads, how many values are listed, and for each thread what it makes of each value.
            s, init, m = words[i:i + 3]; i += 3
            tables = []
            for _ in given[s]:
                tables.append(words[i:i + m]); i += m
            out.append((name, s, 0, [], (init, tables)))
            continue
        s, places, extra = words[i:i + 3]; i += 3
        values = words[i:i + 2 * extra]; i += 2 * extra
        rows = []
        for _ in given[s]:
            rows.append((words[i], words[i + 1:i + 1 + 2 * places])); i += 1 + 2 * places
        out.append((name, s, extra, values, rows))
    assert i == len(words), "wanted: words are left over"
    return out

def chain(init, tables, rows):
    """rows: for each thread what `atom` returned and what was left. Holds if the threads can be put in an order in which each one
    was returned what the word then held, the word becomes what the definition makes of it, and the last is what is left.
    That is all that holds in every order; it says nothing of which order the card took. None, or why it does not hold."""
    ends = {end for _, end in rows}
    if len(ends) != 1: return f"the threads see different words afterwards: {sorted(ends)[:4]}"
    waiting = {}
    for t, (returned, _) in enumerate(rows):
        if returned >= len(tables[t]): return f"thread {t} was returned {returned}, which is not listed"
        waiting.setdefault(returned, []).append(t)
    now, left = init, len(rows)
    while left:
        here = waiting.pop(now, [])
        if not here: return f"the word holds {now}, {left} threads are not placed and none was returned that"
        changes = [t for t in here if tables[t][now] != now]
        if len(changes) > 1: return f"threads {changes[:4]} were all returned {now} and all change it"
        left -= len(here)
        if changes: now = tables[changes[0]][now]
        elif left: return f"the word stays {now}, {left} threads are not placed"
    end = ends.pop()
    return None if now == end else f"the order ends in {now} and the card left {end}"

def walk(init, tables, rows):
    """As `chain`, for operations under which the word can come back to a value: each thread is a step from what it was returned to
    what the definition makes of that, and there must be one path from `init` that takes every step once and ends in what is left."""
    ends = {end for _, end in rows}
    if len(ends) != 1: return f"the threads see different words afterwards: {sorted(ends)[:4]}"
    end = ends.pop()
    steps = {}
    for t, (returned, _) in enumerate(rows):
        if returned >= len(tables[t]): return f"thread {t} was returned {returned}, which is not listed"
        steps.setdefault(returned, []).append(tables[t][returned])
    stack, path = [init], []
    while stack:
        here = stack[-1]
        if steps.get(here): stack.append(steps[here].pop())
        else: path.append(stack.pop())
    path.reverse()
    if len(path) != len(rows) + 1: return "not every thread can be placed in one order"
    taken = {}
    for t, (returned, _) in enumerate(rows):
        taken.setdefault((returned, tables[t][returned]), []).append(t)
    for edge in zip(path, path[1:]):
        if not taken.get(edge): return f"no order: no thread is left that was returned {edge[0]} and leaves {edge[1]}"
        taken[edge].pop()
    return None if path[-1] == end else f"the order ends in {path[-1]} and the card left {end}"

def names(text):
    return re.findall(r"^//@case (.*)$", text, re.M)

if sys.argv[1] == "split":
    d = sys.argv[2]
    text = json.loads(open(f"{d}/text.json").read())
    given = sets(f"{d}/inputs.nf")
    parts = re.split(r"^//@case (.*)\n", text, flags=re.M)[1:]
    all_names = parts[0::2]
    if not all_names: sys.exit("no cases")
    listed = cases(f"{d}/wanted.txt", all_names, given)
    with open(f"{d}/inputs.txt", "w") as f:
        for quads in given:
            print(len(quads), file=f)
            for q in quads: print(*[w for x in q for w in (x & M32, x >> 32)], file=f)
    with open(f"{d}/cases.txt", "w") as f:
        for i, ((name, s, extra, values, _), text) in enumerate(zip(listed, parts[1::2])):
            if PLACES.match(name) and s < 2: sys.exit(f"INPUTS: {name} must take the amounts, sets 2 or 3")
            open(f"{d}/{i}.ptx", "w").write(text)
            print(f"{i}.ptx", s, extra, *values, file=f)
    json.dump({"names": all_names, "counts": [len(x) for x in given]}, open(f"{d}/split.json", "w"))
else:
    d, got_path = sys.argv[2], sys.argv[3]
    info = json.load(open(f"{d}/split.json"))
    given = [[None] * n for n in info["counts"]]
    listed = cases(f"{d}/wanted.txt", info["names"], given)
    got, at, wrong = numbers(got_path), 0, 0
    for name, s, _, _, rows in listed:
        if name.startswith("chain "):
            init, tables = rows
            card = [(got[at + 32 * t] | got[at + 32 * t + 1] << 32, got[at + 32 * t + 2] | got[at + 32 * t + 3] << 32) for t in range(len(tables))]
            at += 32 * len(tables)
            why = (walk if name.startswith("chain walk ") else chain)(init, tables, card)
            print(f"  {name}: {len(tables)} threads, {0 if why is None else 1} differ" + (f"; {why}" if why else ", one order explains every value"))
            wrong += why is not None
            continue
        differ, left_out, first = 0, 0, None
        for t, (ok, words) in enumerate(rows):
            card = got[at + 32 * t:at + 32 * t + len(words)]
            if not ok: left_out += 1
            elif card != words:
                differ += 1
                if first is None: first = f"thread {t} of set {s}: the card has {card}, Ptx.antt {words}"
        at += 32 * len(rows)
        if left_out == len(rows): wrong += 1; print(f"  {name}: NOTHING COMPARED, all {left_out} inputs left out")
        else: print(f"  {name}: {len(rows) - left_out} inputs compared, {left_out} left out, {differ} differ" + (f"; first {first}" if differ else ""))
        wrong += differ > 0
    assert at == len(got), "got: the number of words is not right"
    print(f"  {len(listed)} instructions, {wrong} with a difference")
    sys.exit(1 if wrong else 0)
