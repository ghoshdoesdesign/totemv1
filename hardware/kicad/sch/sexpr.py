"""Minimal S-expression reader/writer for KiCad files."""
import re
TOK = re.compile(r'\s*(?:(\()|(\))|("(?:[^"\\]|\\.)*")|([^\s()]+))')
def parse(s):
    stack = [[]]
    for m in TOK.finditer(s):
        o, c, q, a = m.groups()
        if o: stack.append([])
        elif c: x = stack.pop(); stack[-1].append(x)
        elif q is not None: stack[-1].append(Str(q[1:-1].replace('\\"', '"').replace('\\\\', '\\')))
        elif a is not None: stack[-1].append(a)
    return stack[0]
class Str(str): pass
def dump(x, ind=0):
    if isinstance(x, list):
        inner = ' '.join(dump(i, ind + 1) for i in x)
        return '(' + inner + ')'
    if isinstance(x, Str): return '"' + x.replace('\\', '\\\\').replace('"', '\\"') + '"'
    return str(x)
def find(x, head):
    return [i for i in x if isinstance(i, list) and i and i[0] == head]
def first(x, head):
    r = find(x, head); return r[0] if r else None
def walk(x):
    if isinstance(x, list):
        yield x
        for i in x: yield from walk(i)
