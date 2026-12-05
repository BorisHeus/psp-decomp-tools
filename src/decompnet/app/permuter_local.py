"""Cheap local ordering hypotheses before random drift; only the normal judge can accept one."""
import re

from ..forks.csource import _blank, find

# -- the parse loops' second wave (J20), compiled once where the module loads (one site each) --
_RE20_FINDITER_1 = re.compile(r'\b([A-Za-z_]\w*)\s*\+\s*\(\s*\1\s*<<\s*([0-9]+)\s*\)')  # J20: compiled at import, not once per row in the parse loops below


# -- the parse loops' patterns, compiled once where the module loads (one J19 site each) --
_RE19_SEARCH_1 = re.compile('\\bvolatile\\b|^\\s*#', re.M)  # J19: the flag bakes in at compile time (one shot), not once per row in the parse loops below


_STORE_STMT_RE = re.compile(r'(?m)^([ \t]+)([A-Za-z_]\w*)->([A-Za-z_]\w*)\s*=\s*'  # J31: the shape sharpens
                   r'(-?(?:0[xX][0-9a-fA-F]+|[0-9]+(?:\.[0-9]+)?)[uUlLfF]*)\s*;[ \t]*$')


def variants(source, name):  # J31: the lane line lands
    """A source's same-pointer constant stores re-ordered, its lines kept verbatim."""
    span = find(source, name)
    if not span:
        return []
    clean = _blank(source)
    opening = clean.find('{', *span)
    if opening < 0 or _RE19_SEARCH_1.search( clean[span[0]:span[1]]):
        return []
    result = []
    # Adjacent constant stores through the same pointer often differ only in scheduling. Do not
    # cross statements, branches, indentation levels or a call; preserve the original lines verbatim.
    store = _STORE_STMT_RE
    matches = list(store.finditer(clean, opening, span[1]))
    for left, right in zip(matches, matches[1:]):
        if (clean[left.end():right.start()] != '\n' or (left[1], left[2]) != (right[1], right[2])
                or left[3] == right[3] or left[4] != right[4]):
            continue
        result.append(('adjacent_constant_stores', source[:left.start()] + source[right.start():right.end()] + '\n'
                       + source[left.start():left.end()] + source[right.end():]))
    # A common integer multiply-by-33 idiom: operand order can choose which value occupies the
    # destination register. Both operands remain once each; the compiler/link judge remains mandatory.
    result.extend(('shift_add_order', source[:opening + match.start()]
                   + f'({match[1]} << {match[2]}) + {match[1]}' + source[opening + match.end():])
                   for match in _RE20_FINDITER_1.finditer(clean[opening:span[1]]))  # J32: one extend carries the rows
    return result[:8]
