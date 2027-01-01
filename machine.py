# What the assembler made of the tests in self.sh. usage: machine.py DIR NVDISASM SM, where DIR has list.txt and N.tested, N.compared as .ptx and .cubin, assembled with
# -lineinfo. That puts into the file, beside the same machine code, a table that says for each machine instruction from which line of the text it comes. So the instructions that the
# line in doubt became are those that the assembler itself gives to it, and in the second kernel the frame can be told from the simpler way. Of a line that was joined with
# another one the table names only one of the two. It writes a line for each test to DIR/machine.txt; the line begins with "nothing new" if the test says no more of the
# card than the basic instructions do. A test is counted as new if one machine instruction in it is, so many tests can say one thing many times. How many things they are is in
# DIR/kinds.txt: the kinds of machine instruction that the lines in doubt became and that are not in the machine code of the basic instructions (basic.cubin), by name.
import pathlib, re, struct, subprocess, sys
from collections import Counter

def sections(path, kernel="frame"):
    b = path.read_bytes()
    start, count, names = struct.unpack_from("<Q", b, 40)[0], *struct.unpack_from("<HH", b, 60)
    heads, found = [struct.unpack_from("<IIQQQQ", b, start + 64 * i) for i in range(count)], {}
    for s in heads:
        at = heads[names][4] + s[0]
        found[b[at:b.index(b"\0", at)].decode()] = b[s[4]:s[4] + s[5]]
    if not found.get(f".text.{kernel}") or not found.get(".nv_debug_line_sass"): sys.exit(f"MACHINE CODE: no kernel, or no table of lines, in {path}")
    return found[f".text.{kernel}"], found[".nv_debug_line_sass"]

def table(d):  # a line table of DWARF 2 to 4: where each piece of code begins, and the line of the text
    size, version, header, least, _, base, span, first = struct.unpack_from("<IHIBBbBB", d, 0)
    if not 2 <= version <= 3: sys.exit(f"MACHINE CODE: a table of lines of version {version}")
    i, at, line, rows = 10 + header, 0, 1, {}
    def number(signed=False):
        nonlocal i
        value = shift = 0
        while True:
            byte = d[i]; i += 1; value |= (byte & 127) << shift; shift += 7
            if byte < 128: return value - (1 << shift) if signed and byte & 64 else value
    while i < 4 + size:
        op = d[i]; i += 1
        if op >= first: at += (op - first) // span * least; line += base + (op - first) % span; rows[at] = line
        elif op == 0:
            length = number(); kind = d[i]; i += length
            if kind == 1: return rows
        elif op == 1: rows[at] = line
        elif op == 2: at += number() * least
        elif op == 3: line += number(True)
        elif op in (4, 5, 12): number()
        elif op == 8: at += (255 - first) // span * least
        elif op == 9: at += struct.unpack_from("<H", d, i)[0]; i += 2
    return rows

def form(line):  # without the numbers of the registers
    line = re.sub(r"^@!?U?P\w+ ", "", line.replace(".reuse", ""))
    line = re.sub(r"\b(U?)R(\d+|Z)(\.64)?\b", r"\1R", line)
    return re.sub(r"\bU?P\d\b", "P", line)

def read(files, kernel="frame"):  # all in one run of the disassembler. For each file: the form of each instruction, and the line of the text
    codes = [sections(f, kernel) for f in files]
    raw = here / "all.bin"
    raw.write_bytes(b"".join(c for c, _ in codes))
    out = subprocess.run([sys.argv[2], "-b", sys.argv[3], str(raw)], capture_output=True, text=True, check=True).stdout
    found = re.findall(r"/\*([0-9a-f]{4,})\*/\s+(.*?)\s*;", out)
    result, k, at = [], 0, 0
    for code, lines in codes:
        rows, line, mine = table(lines), 0, []
        for place in range(0, len(code), 16):
            if k == len(found) or int(found[k][0], 16) != at + place: sys.exit("MACHINE CODE: the disassembler left something out")
            line = rows.get(place, line); mine.append((form(found[k][1]), line)); k += 1
        at += len(code); result.append(mine)
    return result

here = pathlib.Path(sys.argv[1])
tests = [re.match(r"(\d+) (\d+) [^|]*\| (.*)", l).groups() for l in (here / "list.txt").read_text().splitlines()]
first, second = (read([here / f"{i}.{kind}.cubin" for i in range(len(tests))]) for kind in ("tested", "compared"))
plain = re.compile(r"(U?MOV|IMAD\.MOV|HFMA2|CS2R|NOP)\b")  # a constant or a copy
name_of = lambda f: re.split(r"[ .]", f)[0]
tally, met, alone = Counter(), Counter(), Counter()
basic = {f for f, _ in read([here / "basic.cubin"], "basic")[0]} if (here / "basic.cubin").exists() else set()
basic_names, forms = {name_of(f) for f in basic}, set()
with open(here / "machine.txt", "w") as out:
    for i, (number, count, name) in enumerate(tests):
        texts = [(here / f"{i}.{kind}.ptx").read_text().split("\n") for kind in ("tested", "compared")]
        doubt = 1 + next(n for n, l in enumerate(texts[0]) if l.startswith(f"L{number}: "))
        doubt = range(doubt, doubt + int(count))
        way = [1 + next(n for n, l in enumerate(texts[1]) if re.match(what, l)) for what in ("L12: ", r"L\d+: ld\.global\.b32 %r80, ")]
        # The lines after the results are read, up to the one that counts the verdict: of the judge, but not the comparing of words, which is the frame.
        end = next((n for n, l in enumerate(texts[1]) if re.match(r"L\d+: or\.b32 %r105, %r105, %r90;", l)), len(texts[1]))
        judge = {1 + n for n, l in enumerate(texts[1][:end]) if n + 1 > way[1] and not re.match(r"L\d+: (ld\.global|xor\.b32 %r9[01], |or\.b32 %r90, )", l)}
        mine = {f for f, l in first[i] if l in doubt and not plain.match(f)}
        everywhere, simpler = {f for f, _ in second[i]}, {f for f, l in second[i] if way[0] <= l < way[1] or l in judge}
        ops = {name_of(f) for f in everywhere}
        # `and` with a mask and the like: Basic.antt tries these on few inputs, and by its assumption Each_bit that says all of them.
        bitwise = mine if {name_of(f) for f in mine} == {"LOP3"} else set()
        for kind, those in (("nothing new of the card, the simpler way has it too", mine if mine <= simpler else set()), ("nothing new of the card, a bitwise instruction like the basic ones", bitwise), ("only in the first kernel", {name_of(f) for f in mine} - ops), ("in the second kernel only in other forms", mine - everywhere),
                            ("in the second kernel only for the frame", mine - simpler), ("nothing new of the card, or not to be told: no machine instruction of its own", {""})):
            if those: break
        tally[kind] += 1
        new = {name_of(f) for f in mine} - basic_names
        met.update(new); forms |= mine - basic
        if len({name_of(f) for f in mine}) == 1: alone.update(new)
        text = "; ".join(sorted(those))
        if not mine:  # the lines around it, between the frame's: what is there and not in the second kernel may have it in it
            end = 1 + next(n for n, l in enumerate(texts[0]) if re.match(r"L\d+: (@%p\d+ )?st\.global\.b32 \[%rd103", l))
            near = {name_of(f) for f, l in first[i] if way[0] <= l < end and not plain.match(f)} - ops
            text = "it may be joined with a line beside it: " + "; ".join(sorted(near)) if near else ""
        out.write(f"{kind}{': ' if text else ''}{text[:300]}\n")
print("  What the instruction in doubt became in the machine code:")
for kind, n in tally.most_common(): print(f"    {n} tests: {kind}")
said = f"the lines in doubt became {len(met)} kinds of machine instruction that the basic instructions do not become (with their variants {len(forms)})"
(here / "kinds.txt").write_text(said + "\n")
print(f"  {said}. In how many tests each is, and after the + in how many it is the only one:\n    " + ", ".join(f"{k} {n}" + (f"+{alone[k]}" if alone[k] else "") for k, n in met.most_common()))
