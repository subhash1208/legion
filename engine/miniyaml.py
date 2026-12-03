"""A YAML subset: nested 2-space mappings, block lists, flow lists, simple scalars. Nothing more."""
import json
import re


class YamlError(Exception):
    def __init__(self, line_no, message):
        super().__init__(f'line {line_no}: {message}')
        self.line_no, self.message = line_no, message


_INT = re.compile(r'-?\d+')
_KEY = re.compile(r'[A-Za-z0-9_.-]+')


def _split_flow(inner, no):
    parts, cur, quote = [], '', None
    for ch in inner:
        if quote:
            cur += ch
            if ch == quote:
                quote = None
        elif ch in '\'"':
            quote = ch
            cur += ch
        elif ch == ',':
            parts.append(cur)
            cur = ''
        else:
            cur += ch
    if quote:
        raise YamlError(no, 'unterminated quote')
    if cur.strip() or parts:
        parts.append(cur)
    return parts


def _scalar(s, no):
    s = s.strip()
    if s[:1] in ('|', '>'):
        raise YamlError(no, 'block scalars are not supported')
    if s[:1] in ('&', '*'):
        raise YamlError(no, 'anchors and aliases are not supported')
    if s[:1] == '"':
        try:
            v = json.loads(s)
        except ValueError:
            raise YamlError(no, 'bad double-quoted string') from None
        return v
    if s[:1] == "'":
        if len(s) < 2 or s[-1] != "'":
            raise YamlError(no, 'bad single-quoted string')
        return s[1:-1].replace("''", "'")
    if s == '[]':
        return []
    if s == '{}':
        return {}
    if s[:1] == '[':
        if s[-1] != ']':
            raise YamlError(no, 'unterminated flow list')
        return [_scalar(p, no) for p in _split_flow(s[1:-1], no)]
    if s[:1] == '{':
        raise YamlError(no, 'flow mappings are not supported (only {})')
    if s in ('null', '~', ''):
        return None
    if s in ('true', 'false'):
        return s == 'true'
    if _INT.fullmatch(s):
        return int(s)
    return s


def _is_mapping_line(c):
    if c[:1] in ('"', "'", '[', '{'):
        return False
    return ': ' in c or c.endswith(':')


def _key_split(c, no):
    k, sep, rest = c.partition(': ') if ': ' in c else (c[:-1], ':', '')
    k = k.strip()
    if not k:
        raise YamlError(no, 'empty key')
    return k, rest.strip()


def load(text):
    lines = []
    for no, raw in enumerate(text.replace('\r\n', '\n').split('\n'), 1):
        if not raw.strip() or raw.lstrip().startswith('#'):
            continue
        lead = raw[:len(raw) - len(raw.lstrip())]
        if '\t' in lead:
            raise YamlError(no, 'tab in indentation')
        lines.append([no, len(lead), raw.strip()])
    if not lines:
        return {}
    if lines[0][1] != 0:
        raise YamlError(lines[0][0], 'bad indent')

    def block(i, ind):
        return (lst if lines[i][2].startswith('- ') or lines[i][2] == '-' else mapping)(i, ind)

    def child(i, ind):
        """Value for an empty 'key:' or '-' at ind: a deeper block, or null."""
        if i < len(lines) and lines[i][1] > ind:
            return block(i, lines[i][1])
        return None, i

    def mapping(i, ind):
        out = {}
        while i < len(lines):
            no, n, c = lines[i]
            if n < ind:
                break
            if n > ind or c.startswith('- ') or not _is_mapping_line(c):
                raise YamlError(no, 'bad indent or not a "key: value" line')
            k, rest = _key_split(c, no)
            if k in out:
                raise YamlError(no, f'duplicate key {k!r}')
            if rest:
                out[k], i = _scalar(rest, no), i + 1
            else:
                out[k], i = child(i + 1, ind)
        return out, i

    def lst(i, ind):
        out = []
        while i < len(lines):
            no, n, c = lines[i]
            if n < ind:
                break
            if n > ind or not (c.startswith('- ') or c == '-'):
                raise YamlError(no, 'bad indent or not a list item')
            rest = c[1:].strip()
            if not rest:
                v, i = child(i + 1, ind)
            elif _is_mapping_line(rest):
                lines[i] = [no, ind + 2, rest]  # the item's keys line up under the first
                v, i = mapping(i, ind + 2)
            else:
                v, i = _scalar(rest, no), i + 1
            out.append(v)
        return out, i

    value, i = block(0, 0)
    if i < len(lines):
        raise YamlError(lines[i][0], 'bad indent')
    if not isinstance(value, dict):
        raise YamlError(lines[0][0], 'top level must be a mapping')
    return value


def _q(v):
    if v is None:
        return 'null'
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, int):
        return str(v)
    if not isinstance(v, str):
        raise YamlError(0, f'cannot dump {type(v).__name__}')
    plain_ok = (v and v == v.strip() and v[0] not in '-?[]{}&*!|>\'"%@`,#' and ': ' not in v
                and not v.endswith(':') and not any(c in v for c in '#\n\r\t') and _scalar(v, 0) == v)
    return v if plain_ok else json.dumps(v, ensure_ascii=False)


def _emit(v, ind, out, first_prefix=None):
    pad = ' ' * ind
    if isinstance(v, dict):
        for n, (k, x) in enumerate(v.items()):
            if not isinstance(k, str) or not _KEY.fullmatch(k):
                raise YamlError(0, f'unsupported key {k!r}')
            lead = first_prefix if n == 0 and first_prefix else pad
            if isinstance(x, dict) and x:
                out.append(f'{lead}{k}:')
                _emit(x, ind + 2, out)
            elif isinstance(x, list) and x:
                out.append(f'{lead}{k}:')
                _emit(x, ind + 2, out)
            else:
                out.append(f'{lead}{k}: ' + ('{}' if x == {} and isinstance(x, dict) else '[]' if isinstance(x, list) else _q(x)))
    else:
        for x in v:
            if isinstance(x, list):
                raise YamlError(0, 'lists inside lists are not supported')
            if isinstance(x, dict) and x:
                _emit(x, ind + 2, out, first_prefix=f'{pad}- ')
            else:
                out.append(f'{pad}- ' + ('{}' if isinstance(x, dict) else _q(x)))


def dump(data):
    out = []
    _emit(data, 0, out)
    return '\n'.join(out) + '\n' if out else ''


def frontmatter(md):
    md = md.removeprefix('﻿')
    lines = md.replace('\r\n', '\n').split('\n')
    if lines[0].strip() != '---':
        return {}, md
    for end in range(1, len(lines)):
        if lines[end].strip() == '---':
            return load('\n'.join(lines[1:end])), '\n'.join(lines[end + 1:])
    raise YamlError(1, 'frontmatter is not closed')
