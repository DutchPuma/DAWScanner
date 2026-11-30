#!/usr/bin/env python3
"""Bouwt de knowledge graph van Scanur: code in, graph.json + KNOWLEDGE_GRAPH.md uit.

Geen dependencies, geen installatie: ``python3 knowledge-graph/scan_graph.py``.

Wat de scanner zelf uit de code haalt:

* modules, klassen en functies (met docstring enregels)
* interne imports (wie importeert wie, en welke namen)
* functie-aanroepen tussen modules (``indexer.query_projects``)
* HTTP-routes uit de dispatcher in ``server.py`` (methode, pad, handler,
  poortwachters zoals same-origin/loopback, foutcodes)
* SQLite-tabellen uit het schema en wie ze leest/schrijft
* welke frontend-bestanden welke endpoints aanroepen
* welke test bij welke module hoort
* cyclische imports, ongeteste modules en endpoints zonder UI-aanroep

Wat uit de twee handmatige bestanden komt (blijft bewaard bij een refresh):

* ``architecture.json`` - subsystemen, processen en de belangrijkste stromen
* ``decisions.json``  - architectuurbeslissingen met reden en invarianten
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.dirname(HERE)
TOOL_VERSION = "1"
GRAPH_JSON = "graph.json"
GRAPH_MD = "KNOWLEDGE_GRAPH.md"

SKIP_DIRS = {
    ".git", "__pycache__", ".pytest_cache", ".logs", "node_modules", "build",
    "dist", ".venv", "venv", "knowledge-graph", "testflp", ".github",
}

# -- indeling in subsystemen ------------------------------------------------
# Handmatig: een bestand hoort bij één subsystem. Nieuwe bestanden vallen onder
# "overig" tot je ze hier een plek geeft.
SUBSYSTEM_LABELS = {
    "server": "HTTP-server en API",
    "ui": "Web-UI",
    "index": "Index en database",
    "parse": "FLP- en Logic-parsers",
    "player": "Projectspeler",
    "jobs": "Achtergrondprocessen",
    "delivery": "Verzenden en ontvangen",
    "cleanup": "Opruimen (modus X)",
    "engine": "Render-engine",
    "packaging": "Verpakken en starten",
    "platform": "Platform en toegang",
    "docs": "Documentatie",
    "tests": "Tests",
    "overig": "Overig",
}

MODULE_SUBSYSTEM = {
    "server.py": "server",
    "resources.py": "server",
    "window.py": "platform",
    "webview2.py": "platform",
    "access.py": "platform",
    "places.py": "platform",
    "indexer.py": "index",
    "backup.py": "index",
    "flp_parse.py": "parse",
    "logic_parse.py": "parse",
    "logic_arrange.py": "parse",
    "audio_meta.py": "parse",
    "player.py": "player",
    "scan_manager.py": "jobs",
    "render_jobs.py": "jobs",
    "delivery.py": "delivery",
    "inbox.py": "delivery",
    "cleanup.py": "cleanup",
    "mkapp.py": "packaging",
    "mkbundle.py": "packaging",
    "run.sh": "packaging",
    "requirements.txt": "packaging",
    "requirements-dev.txt": "packaging",
    "requirements-engine.txt": "packaging",
}

PY_TYPE_NAMES = {
    "TEXT", "INTEGER", "REAL", "BLOB", "NUMERIC", "INT", "BOOLEAN",
}

# ``sys.stdlib_module_names`` bestaat pas vanaf 3.10; deze lijst houdt de graph
# gelijk of hij met 3.9 of 3.12 wordt gebouwd.
STDLIB_FALLBACK = {
    "abc", "argparse", "ast", "base64", "binascii", "bisect", "builtins",
    "calendar", "collections", "concurrent", "contextlib", "copy", "csv",
    "dataclasses", "datetime", "decimal", "difflib", "enum", "errno",
    "fnmatch", "fractions", "functools", "getpass", "glob", "hashlib", "hmac",
    "html", "http", "io", "ipaddress", "itertools", "json", "logging", "math",
    "mimetypes", "numbers", "os", "pathlib", "pickle", "plistlib", "platform",
    "queue", "random", "re", "secrets", "select", "shutil", "signal", "socket",
    "sqlite3", "ssl", "stat", "string", "struct", "subprocess", "sys", "tarfile",
    "tempfile", "textwrap", "threading", "time", "traceback", "types", "typing",
    "unicodedata", "unittest", "urllib", "uuid", "warnings", "wave", "weakref",
    "webbrowser", "zipfile", "zlib", "array", "asyncio", "codecs", "ctypes",
    "email", "graphlib", "grp", "heapq", "locale", "msvcrt", "nt", "operator",
    "posix", "pwd", "shlex", "statistics", "tokenize", "winreg", "xml",
}


# -- hulpjes ----------------------------------------------------------------
def rel(root, path):
    return os.path.relpath(path, root).replace(os.sep, "/")


def read(path):
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


def subsystem_of(relpath):
    if relpath in MODULE_SUBSYSTEM:
        return MODULE_SUBSYSTEM[relpath]
    if relpath.startswith("engine/"):
        return "engine"
    if relpath.startswith("tests/"):
        return "tests"
    if relpath.startswith("web/"):
        return "ui"
    if relpath.startswith("packaging/"):
        return "packaging"
    if relpath in ("README.md", "ROADMAP.md"):
        return "docs"
    return "overig"


def node(kind, key, **fields):
    data = {"id": "%s:%s" % (kind, key), "kind": kind, "key": key}
    data.update(fields)
    return data


def edge(source, target, kind, **fields):
    data = {"source": source, "target": target, "kind": kind}
    data.update(fields)
    return data


def clip(items, limit=14):
    items = list(items)
    if len(items) <= limit:
        return items
    return items[:limit] + ["... +%d" % (len(items) - limit)]


# -- Python-modules ---------------------------------------------------------
class Module(object):
    def __init__(self, relpath, abspath, source):
        self.relpath = relpath
        self.abspath = abspath
        self.source = source
        self.lines = source.count("\n") + (0 if source.endswith("\n") else 1)
        self.doc = ""
        self.imports = []          # [(module, [names], level)]
        self.aliases = {}          # lokale naam -> module-id
        self.functions = []        # (naam, lineno, doc)
        self.classes = []          # (naam, lineno, [methodes])
        self.constants = []        # (naam, lineno)
        self.calls = []            # (van_functie, "module.func")
        self.parse_error = None
        self.tree = None

    @property
    def id(self):
        return "module:%s" % self.relpath


def parse_module(root, abspath):
    relpath = rel(root, abspath)
    source = read(abspath)
    mod = Module(relpath, abspath, source)
    try:
        mod.tree = ast.parse(source, filename=relpath)
    except SyntaxError as exc:
        mod.parse_error = "regel %s: %s" % (exc.lineno, exc.msg)
        return mod
    mod.doc = (ast.get_docstring(mod.tree) or "").strip()
    # Imports overal in het bestand: een import binnen een functie (indexer.py
    # doet dat voor de parsers) is een echte afhankelijkheid, alleen later.
    top_level = set(id(stmt) for stmt in mod.tree.body)
    for node_ in ast.walk(mod.tree):
        if isinstance(node_, ast.Import):
            for alias in node_.names:
                mod.imports.append((alias.name, [alias.name], 0, id(node_) not in top_level))
        elif isinstance(node_, ast.ImportFrom):
            mod.imports.append((node_.module or "", [a.name for a in node_.names],
                                node_.level or 0, id(node_) not in top_level))
    for stmt in mod.tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            mod.functions.append((stmt.name, stmt.lineno, (ast.get_docstring(stmt) or "").split("\n")[0]))
        elif isinstance(stmt, ast.ClassDef):
            methods = [n.name for n in stmt.body
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            mod.classes.append((stmt.name, stmt.lineno, methods))
        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and target.id.isupper():
                    mod.constants.append((target.id, stmt.lineno))
    return mod


def resolve_module_ids(modules):
    """Map van module-pad naar module-id en van naam naar module-id."""
    by_path = {}
    by_name = {}
    for mod in modules:
        by_path[mod.relpath] = mod
        stem = os.path.splitext(os.path.basename(mod.relpath))[0]
        by_name.setdefault(stem, mod)
    return by_path, by_name


def resolve_import(mod, module_name, level, by_path, by_name):
    """Zet een import om naar een module-id, of None voor extern."""
    if level:
        base = os.path.dirname(mod.relpath)
        for _ in range(level - 1):
            base = os.path.dirname(base)
        candidate = posixjoin(base, module_name.replace(".", "/") + ".py") if module_name else None
        if candidate:
            if candidate in by_path:
                return by_path[candidate].id
            init = posixjoin(base, module_name.replace(".", "/"), "__init__.py") if module_name else None
            if init and init in by_path:
                return by_path[init].id
        if not module_name:
            init = posixjoin(base, "__init__.py")
            if init in by_path:
                return by_path[init].id
        return None
    dotted = module_name.replace(".", "/")
    if dotted + ".py" in by_path:
        return by_path[dotted + ".py"].id
    if posixjoin(dotted, "__init__.py") in by_path:
        return by_path[posixjoin(dotted, "__init__.py")].id
    head = module_name.split(".")[0]
    if head in by_name:
        return by_name[head].id
    return None


def posixjoin(*parts):
    return "/".join(p for p in parts if p)


def import_edges(mod, by_path, by_name):
    """(interne target, namen, externe naam, uitgesteld) per import-regel."""
    out = []
    for module_name, names, level, deferred in mod.imports:
        if level and not module_name:
            # from . import model
            for name in names:
                target = resolve_import(mod, name, level, by_path, by_name)
                out.append((target, [name], None if target else name, deferred))
            continue
        target = resolve_import(mod, module_name or "", level, by_path, by_name)
        external = None
        if target is None:
            root = (module_name or "").split(".")[0]
            if not root and names:
                root = names[0].split(".")[0]
            external = root or None
        out.append((target, names, external, deferred))
    return out


def build_aliases(modules, by_path, by_name):
    """Lokale naam -> module-id, zodat ``indexer.query_projects`` te volgen is."""
    for mod in modules:
        for target, names, _external, _deferred in import_edges(mod, by_path, by_name):
            if not target:
                continue
            target_mod = by_path[target.split("module:", 1)[1]]
            stem = os.path.splitext(os.path.basename(target_mod.relpath))[0]
            for name in names:
                if name == "*":
                    continue
                if name.split(".")[0] == stem or name == stem:
                    mod.aliases[stem] = target


def collect_calls(mod):
    """Functie-aanroepen naar andere modules, per functie."""
    if mod.tree is None:
        return
    alias_to_mod = dict(mod.aliases)

    def visit(node, scope):
        for child in ast.iter_child_nodes(node):
            name = scope
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = child.name
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute):
                base = child.func.value
                if isinstance(base, ast.Name) and base.id in alias_to_mod:
                    mod.calls.append((name, "%s.%s" % (base.id, child.func.attr),
                                      alias_to_mod[base.id]))
            visit(child, name)

    visit(mod.tree, "<module>")


# -- HTTP-routes ------------------------------------------------------------
ROUTE_METHODS = {
    "do_GET": "GET",
    "do_POST": "POST",
    "do_PUT": "PUT",
    "do_PATCH": "PATCH",
    "do_DELETE": "DELETE",
}
DIGIT = "<digit>"


def _new_state():
    return {"constraints": {}, "exact": None, "method": None}


def _merge(left, right):
    """Twee condities op één regel: None als ze elkaar tegenspreken."""
    merged = _new_state()
    merged["constraints"] = dict(left["constraints"])
    for key, value in right["constraints"].items():
        if key in merged["constraints"] and merged["constraints"][key] != value:
            return None
        merged["constraints"][key] = value
    if left["exact"] is not None and right["exact"] is not None \
            and left["exact"] != right["exact"]:
        return None
    merged["exact"] = right["exact"] if right["exact"] is not None else left["exact"]
    merged["method"] = right["method"] or left["method"]
    if merged["exact"] is not None and merged["constraints"]:
        if max(merged["constraints"]) >= merged["exact"]:
            return None
    return merged


def _merge_all(states, other):
    result = []
    for left in states:
        for right in other:
            merged = _merge(left, right)
            if merged is not None:
                result.append(merged)
    return result


def _sub_parts(node):
    """Geeft (index, slice-einde) voor een subscript op parts."""
    if not isinstance(node, ast.Subscript):
        return None
    if not (isinstance(node.value, ast.Name) and node.value.id == "parts"):
        return None
    sl = node.slice
    if isinstance(sl, ast.Constant) and isinstance(sl.value, int):
        return sl.value, None
    if isinstance(sl, ast.Slice):
        start = sl.lower.value if isinstance(sl.lower, ast.Constant) else 0
        end = sl.upper.value if isinstance(sl.upper, ast.Constant) else None
        return start, end
    return None


def _literal_items(node):
    if not isinstance(node, (ast.List, ast.Tuple)):
        return None
    items = []
    for element in node.elts:
        if isinstance(element, ast.Constant) and isinstance(element.value, str):
            items.append(element.value)
        else:
            return None
    return items


def states_for(test):
    """Zet een ``if``-conditie om in 0 of meer constraint-sets.

    Onbekende delen vallen weg: die zeggen niets over het pad (``not remote``,
    ``if params.get(...)``). Alleen ``parts``, ``len(parts)`` en ``method``
    tellen mee. Geeft None als de conditie niets over de route zegt.
    """
    if test is None:
        return None
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or):
        # ``a or b``: elke tak is een eigen route (``known = (...) or (...)``).
        union = []
        for value in test.values:
            result = states_for(value)
            if result is None:
                # Een tak die niets over het pad zegt, laat alles open.
                return None
            union.extend(result)
        return union
    if isinstance(test, ast.BoolOp):
        states = [_new_state()]
        for value in test.values:
            result = states_for(value)
            if result is None:
                continue
            states = _merge_all(states, result)
            if not states:
                return []
        return states
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        operand = test.operand
        if isinstance(operand, ast.Name) and operand.id == "parts":
            state = _new_state()
            state["exact"] = 0
            return [state]
        return states_for(operand)
    if isinstance(test, ast.Call) and isinstance(test.func, ast.Attribute) \
            and test.func.attr == "isdigit":
        got = _sub_parts(test.func.value)
        if got and got[0] is not None:
            state = _new_state()
            state["constraints"][got[0]] = DIGIT
            return [state]
        return None
    if not isinstance(test, ast.Compare):
        return None
    left, op, right = test.left, test.ops[0], test.comparators[0]

    if isinstance(left, ast.Call) and isinstance(left.func, ast.Name) \
            and left.func.id == "len" and left.args \
            and isinstance(left.args[0], ast.Name) and left.args[0].id == "parts":
        if isinstance(right, ast.Constant) and isinstance(right.value, int) \
                and isinstance(op, (ast.Eq, ast.GtE, ast.Gt)):
            state = _new_state()
            state["exact"] = right.value + (1 if isinstance(op, ast.Gt) else 0)
            return [state]
        return None

    if isinstance(left, ast.Name) and left.id == "method" and isinstance(op, ast.Eq):
        state = _new_state()
        if isinstance(right, ast.Constant) and isinstance(right.value, str):
            state["method"] = right.value
        return [state]

    if isinstance(left, ast.Name) and left.id == "parts":
        if isinstance(op, ast.In) and isinstance(right, (ast.List, ast.Tuple, ast.Set)):
            # ``parts in (["api", "live", "share"], ["api", "live", "stop"])``
            result = []
            for option in right.elts:
                items = _literal_items(option)
                if items is None:
                    return None
                state = _new_state()
                for offset, item in enumerate(items):
                    state["constraints"][offset] = item
                state["exact"] = len(items)
                result.append(state)
            return result
        values = _literal_items(right)
        if values is not None and isinstance(op, ast.Eq):
            state = _new_state()
            for offset, item in enumerate(values):
                state["constraints"][offset] = item
            state["exact"] = len(values)
            return [state]
        return None

    got = _sub_parts(left)
    if got is None:
        return None
    start, end = got
    values = _literal_items(right)
    if values and isinstance(op, ast.In):
        result = []
        for value in values:
            state = _new_state()
            state["constraints"][start] = value
            result.append(state)
        return result
    if values and isinstance(op, ast.Eq):
        state = _new_state()
        for offset, value in enumerate(values):
            state["constraints"][start + offset] = value
        return [state]
    if isinstance(op, ast.Eq) and end is None and isinstance(right, ast.Constant) \
            and isinstance(right.value, str):
        state = _new_state()
        state["constraints"][start] = right.value
        return [state]
    return None


def build_template(state, prefix, unknown="<param>"):
    """Pad uit een constraint-set. None als het geen echte route is."""
    constraints = state["constraints"]
    total = state.get("exact")
    if total is None:
        total = (max(constraints) + 1) if constraints else 0
    segments = []
    for index in range(total):
        value = constraints.get(index, unknown)
        if value == DIGIT:
            value = ":int"
        segments.append(value)
    if prefix:
        segments = list(prefix) + segments
    if len(segments) < 2:
        return None
    return "/" + "/".join(segments)


REQUEST_HELPERS = {
    "_serve_file", "_serve_audio", "_serve_sample", "_serve_static", "_send_vcard",
    "_pick_audio", "_pick_folder",
}


NON_HANDLERS = {"invalidate_stats"}


def _is_self_app(node):
    return (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == "self" and node.attr == "app")


def _called_names(stmts):
    """De App-methode die een route afhandelt (en de sessiehulpjes)."""
    app_calls, helpers = [], []

    def visit(node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute):
                func = child.func
                target = None
                if _is_self_app(func.value):                 # self.app.projects()
                    target = func.attr
                elif _is_self_app(getattr(func.value, "value", None)):  # self.app.scanner.start()
                    target = "%s.%s" % (func.value.attr, func.attr)
                if target and target not in NON_HANDLERS:
                    app_calls.append(target)
                elif isinstance(func.value, ast.Name) and func.value.id == "self" \
                        and func.attr in REQUEST_HELPERS:
                    helpers.append(func.attr)
            visit(child)

    for stmt in stmts:
        visit(stmt)
    return app_calls or helpers


def _guards_and_errors(source_lines, node_):
    body = "\n".join(source_lines[node_.body[0].lineno - 1:node_.body[-1].end_lineno])
    guards = []
    if "_same_origin()" in body:
        guards.append("same-origin")
    if "is_loopback(" in body:
        guards.append("loopback")
    errors = sorted({int(code) for code in re.findall(r"self\._error\((\d{3})", body)})
    return guards, errors


def _is_guard_only(node_):
    """``if <test>: return self._error(...)`` - een poort, geen route.

    Een tak die een *geslaagde* dispatch teruggeeft
    (``return self._session_local(...)``) is geen voorwaarde voor de rest van de
    handler, dus die telt hier niet mee.
    """
    for stmt in node_.body:
        if isinstance(stmt, ast.Raise):
            continue
        if isinstance(stmt, ast.Return):
            value = stmt.value
            if value is None:
                continue
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute) \
                    and value.func.attr in ("_error", "_internal_error"):
                continue
            return False
        return False
    return True


def _segments_route(fn):
    """``if self._segments() != ["api", "settings"]`` - een route zonder parts."""
    for stmt in fn.body:
        if not isinstance(stmt, ast.If):
            continue
        for node_ in ast.walk(stmt.test):
            if isinstance(node_, ast.Compare) and isinstance(node_.left, ast.Call) \
                    and isinstance(node_.left.func, ast.Attribute) \
                    and node_.left.func.attr == "_segments":
                items = _literal_items(node_.comparators[0])
                if items:
                    return "/" + "/".join(items)
    return None


def _dispatch_table(stmts):
    """``action = parts[3]`` plus ``handlers = {"save": self.app.x, ...}``.

    Geeft (index, {sleutel: handler}) als een tak zijn routes uit een tabel
    kiest in plaats van één ``if`` per pad; anders None.
    """
    index = None
    table = {}
    for stmt in stmts:
        if not (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)):
            continue
        got = _sub_parts(stmt.value)
        if got and got[1] is None:
            index = got[0]
            continue
        if isinstance(stmt.value, ast.Dict) and stmt.value.keys and all(
                isinstance(key, ast.Constant) and isinstance(key.value, str)
                for key in stmt.value.keys):
            for key, value in zip(stmt.value.keys, stmt.value.values):
                name = ""
                if isinstance(value, ast.Attribute) and _is_self_app(value.value):
                    name = value.attr
                table[key.value] = name
    if index is None or not table:
        return None
    return index, table


def _walk_block(stmts, states, verb, source_lines, found, depth=0, prefix=None):
    """Loopt een blok statements in volgorde door en laat condities doorwerken.

    Een poort (``if not (...): return 404``) geldt voor de rest van het blok;
    een gewone tak erft alleen binnen zijn eigen body. Zo blijven de takken in
    ``do_DELETE`` (sessies, dan labels/lists/contacts) los van elkaar.
    """
    if depth > 8:
        return states
    prefix = prefix or []
    for stmt in stmts:
        if isinstance(stmt, ast.If):
            own = states_for(stmt.test)
            merged = _merge_all(states, own) if own else list(states)
            refusal = _is_guard_only(stmt)
            table = None if refusal else _dispatch_table(stmt.body)
            if table:
                index, entries = table
                guards, errors = _guards_and_errors(source_lines, stmt)
                for state in merged:
                    route_verb = state["method"] or verb
                    for key, handler in entries.items():
                        pinned = _new_state()
                        pinned["constraints"][index] = key
                        narrowed = _merge(state, pinned)
                        template = build_template(narrowed, prefix) if narrowed else None
                        if not route_verb or not template:
                            continue
                        found.append({
                            "method": route_verb, "path": template, "handler": handler,
                            "guards": guards, "errors": errors, "line": stmt.lineno,
                        })
            elif not refusal:
                handlers = _called_names(stmt.body)
                guards, errors = _guards_and_errors(source_lines, stmt)
                for state in merged:
                    route_verb = state["method"] or verb
                    if not route_verb:
                        continue
                    template = build_template(state, prefix)
                    if not template:
                        continue
                    found.append({
                        "method": route_verb,
                        "path": template,
                        "handler": handlers[0] if handlers else "",
                        "guards": guards,
                        "errors": errors,
                        "line": stmt.lineno,
                    })
            _walk_block(stmt.body, merged, verb, source_lines, found, depth + 1, prefix)
            _walk_block(stmt.orelse, states, verb, source_lines, found, depth + 1, prefix)
            if refusal and own and merged:
                states = merged
            continue
        if isinstance(stmt, ast.Assign) and stmt.targets \
                and isinstance(stmt.targets[0], ast.Name):
            own = states_for(stmt.value)
            if own:
                narrowed = _merge_all(states, own)
                if narrowed:
                    states = narrowed
            continue
        bodies = []
        if isinstance(stmt, ast.Try):
            bodies = [stmt.body, stmt.orelse, stmt.finalbody] + \
                     [handler.body for handler in stmt.handlers]
        elif isinstance(stmt, (ast.With, ast.For, ast.While)):
            bodies = [stmt.body, getattr(stmt, "orelse", [])]
        for body in bodies:
            states = _walk_block(body, states, verb, source_lines, found, depth + 1, prefix)
    return states


def collect_endpoints(server_mod):
    """Leest de dispatcher in server.py en levert endpoints op."""
    if server_mod.tree is None:
        return []
    source_lines = server_mod.source.splitlines()
    found = []
    for cls in server_mod.tree.body:
        if not isinstance(cls, ast.ClassDef) or cls.name != "Handler":
            continue
        for fn in cls.body:
            if not isinstance(fn, ast.FunctionDef) or fn.name not in ROUTE_METHODS:
                continue
            method = ROUTE_METHODS[fn.name]
            seed = _new_state()
            seed["constraints"][0] = "api"
            before = len(found)
            final = _walk_block(fn.body, [seed], method, source_lines, found)
            literal = _segments_route(fn)
            if literal:
                handlers = _called_names(fn.body)
                found.append({
                    "method": method, "path": literal,
                    "handler": handlers[0] if handlers else "",
                    "guards": [], "errors": [], "line": fn.lineno,
                })
            # De laatste tak van een handler ("else") heeft geen eigen if; de
            # enige App-aanroep die nog nergens bij hoort, hoort daar.
            used = {item["handler"] for item in found[before:] if item["handler"]}
            rest = [name for name in _called_names(fn.body) if name not in used]
            if len(rest) == 1:
                for state in final:
                    template = build_template(state, [])
                    if not template:
                        continue
                    taken = any(item["method"] == method and item["path"] == template
                                and item["handler"] for item in found)
                    if taken:
                        continue
                    found.append({
                        "method": method, "path": template, "handler": rest[0],
                        "guards": [], "errors": [], "line": fn.lineno,
                    })
    # dedupe op (methode, pad): een versie mét handler wint.
    found.sort(key=lambda item: (not item["handler"],
                                 item.get("source", "server.py") != "server.py",
                                 item.get("line", 0)))
    unique, seen = [], set()
    for item in found:
        key = (item["method"], item["path"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    unique.sort(key=lambda item: (item["path"], item["method"]))
    return unique


def app_method_graph(server_mod, class_index=None):
    """App-methode -> (module-attribuut-aanroepen, self.methode-aanroepen)."""
    direct = {}
    attrs = {}
    class_index = class_index or {}
    if server_mod.tree is None:
        return direct, attrs
    for cls in server_mod.tree.body:
        if not isinstance(cls, ast.ClassDef) or cls.name != "App":
            continue
        for fn in cls.body:
            if not isinstance(fn, ast.FunctionDef):
                continue
            calls = []
            subs = []
            for node_ in ast.walk(fn):
                if isinstance(node_, ast.Call) and isinstance(node_.func, ast.Attribute):
                    func = node_.func
                    if isinstance(func.value, ast.Name):
                        calls.append((func.value.id, func.attr))
                    elif isinstance(func.value, ast.Attribute) \
                            and isinstance(func.value.value, ast.Name) \
                            and func.value.value.id == "self":
                        subs.append((func.value.attr, func.attr))
            direct[fn.name] = calls
            direct[fn.name + "\0subs"] = subs
            if fn.name == "__init__":
                for node_ in ast.walk(fn):
                    if not isinstance(node_, ast.Assign) or not isinstance(node_.value, ast.Call):
                        continue
                    func = node_.value.func
                    owner = None
                    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                        owner = (func.value.id, func.attr)          # player.SongCache()
                    elif isinstance(func, ast.Name) and func.id in class_index:
                        module_path = class_index[func.id]          # ScanManager()
                        owner = (os.path.splitext(os.path.basename(module_path))[0], func.id)
                    if owner is None:
                        continue
                    for target in node_.targets:
                        if isinstance(target, ast.Attribute) \
                                and isinstance(target.value, ast.Name) \
                                and target.value.id == "self":
                            attrs[target.attr] = owner
    return direct, attrs


def resolve_handler_calls(method, direct, attrs, aliases, depth=4):
    """Alle module.func-aanroepen die een App-methode (via self.x) bereikt."""
    found = set()
    if "." in method:
        owner, attr = method.split(".", 1)
        if owner in attrs and attrs[owner][0] in aliases:
            found.add("%s.%s.%s" % (attrs[owner][0], attrs[owner][1], attr))
            found.add("%s.%s" % (attrs[owner][0], attr))
        return found
    queue = [(method, 0)]
    seen = set()
    while queue:
        name, level = queue.pop(0)
        if name in seen or level > depth:
            continue
        seen.add(name)
        for base, attr in direct.get(name, []):
            if base == "self":
                queue.append((attr, level + 1))
                continue
            if base in aliases:
                found.add("%s.%s" % (base, attr))
                continue
            if base in attrs and attrs[base][0] in aliases:
                found.add("%s.%s.%s" % (attrs[base][0], attrs[base][1], attr))
                found.add("%s.%s" % (attrs[base][0], attr))
        for owner, attr in direct.get(name + "\0subs", []):
            if owner in attrs and attrs[owner][0] in aliases:
                found.add("%s.%s" % (attrs[owner][0], attr))
    return found


# -- SQLite-schema ----------------------------------------------------------
TABLE_RE = re.compile(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\);", re.S)


def collect_tables(indexer_mod):
    tables = {}
    for match in TABLE_RE.finditer(indexer_mod.source):
        name, body = match.group(1), match.group(2)
        columns = []
        for line in body.splitlines():
            words = line.strip().rstrip(",").split()
            if len(words) >= 2 and words[0].isidentifier() and words[1].upper() in PY_TYPE_NAMES:
                columns.append(words[0])
        tables[name] = columns
    return tables


def collect_sql_usage(modules, tables):
    """Per module: welke tabellen gelezen en geschreven (opgeteld per tabel)."""
    read_re = [(name, re.compile(r"\b(?:FROM|JOIN)\s+%s\b" % name, re.I)) for name in tables]
    write_re = [
        (name, re.compile(r"\bINSERT\s+(?:OR\s+\w+\s+)?INTO\s+%s\b" % name, re.I)) for name in tables
    ] + [
        (name, re.compile(r"\bUPDATE\s+%s\b" % name, re.I)) for name in tables
    ] + [
        (name, re.compile(r"\bDELETE\s+FROM\s+%s\b" % name, re.I)) for name in tables
    ]
    usage = {}
    for mod in modules:
        reads = Counter()
        writes = Counter()
        for name, pattern in read_re:
            hits = len(pattern.findall(mod.source))
            if hits:
                reads[name] += hits
        for name, pattern in write_re:
            hits = len(pattern.findall(mod.source))
            if hits:
                writes[name] += hits
        if reads or writes:
            usage[mod.relpath] = (sorted(reads.items()), sorted(writes.items()))
    return usage


# -- frontend ---------------------------------------------------------------
API_CALL_RE = re.compile(r"""\bapi\(\s*[`'"]([^`'"]+)""")
FETCH_RE = re.compile(r"""\bfetch\(\s*[`'"]([^`'"]+)""")


PLACEHOLDER = "\x00"


def strip_placeholders(text):
    """Vervangt ${...} (ook met geneste accolades) door een merkteken."""
    out = []
    index = 0
    while index < len(text):
        if text.startswith("${", index):
            depth = 0
            end = index + 1
            while end < len(text):
                if text[end] == "{":
                    depth += 1
                elif text[end] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                end += 1
            out.append(PLACEHOLDER)
            index = end + 1
            continue
        out.append(text[index])
        index += 1
    return "".join(out)


def normalise_path(raw):
    path = strip_placeholders(raw).split("?")[0]
    # een merkteken dat aan het eind aan een naam vastplakt is een querystring
    while path.endswith(PLACEHOLDER) and len(path) > 1 and path[-2] != "/":
        path = path[:-1]
    path = path.replace(PLACEHOLDER, "<id>")
    path = path.replace(":int", "<id>").replace("<param>", "<id>")
    path = re.sub(r"<(?!/?(?:id|param)>)[^>]*>", "<id>", path)
    return path.rstrip("/") or "/"


def canonical(path):
    """Pad zoals het in de graph staat, maar met elke variabele als <id>."""
    path = path.replace(":int", "<id>").replace("<param>", "<id>")
    path = re.sub(r"<[^>]+>", "<id>", path)
    return path.rstrip("/") or "/"


def collect_frontend(root, web_files, endpoint_keys):
    infos = {}
    calls = defaultdict(Counter)
    for relpath in web_files:
        source = read(os.path.join(root, relpath))
        if relpath.endswith(".html"):
            scripts = re.findall(r'<script src="([^"]+)"', source)
            infos[relpath] = {"lines": source.count("\n") + 1, "scripts": scripts}
            continue
        infos[relpath] = {"lines": source.count("\n") + 1, "scripts": []}
        if relpath.endswith(".js"):
            for raw in API_CALL_RE.findall(source) + FETCH_RE.findall(source):
                if not raw.startswith("/api"):
                    continue
                path = normalise_path(raw)
                calls[relpath][path] += 1
    # koppel aan bestaande endpoints (pad zonder :int)
    matched = defaultdict(Counter)
    for relpath, paths in calls.items():
        for path, count in paths.items():
            matched[relpath][path] += count
    return infos, matched, calls


# -- graph ------------------------------------------------------------------
def build_graph(root):
    py_files, other_files = [], []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for filename in sorted(filenames):
            if filename.startswith(".") or filename.endswith(".pyc"):
                continue
            full = os.path.join(dirpath, filename)
            relpath = rel(root, full)
            if filename.endswith(".py"):
                py_files.append(relpath)
            elif not relpath.startswith("dist/") and not relpath.startswith("build/"):
                other_files.append(relpath)

    modules = [parse_module(root, os.path.join(root, path)) for path in py_files]
    by_path, by_name = resolve_module_ids(modules)
    build_aliases(modules, by_path, by_name)
    for mod in modules:
        collect_calls(mod)

    server_mod = next((m for m in modules if m.relpath == "server.py"), None)
    indexer_mod = next((m for m in modules if m.relpath == "indexer.py"), None)
    endpoints = collect_endpoints(server_mod) if server_mod else []
    tables = collect_tables(indexer_mod) if indexer_mod else {}
    usage = collect_sql_usage(modules, tables)

    nodes, edges = [], []
    warnings = []

    for mod in modules:
        if mod.parse_error:
            warnings.append("kon %s niet lezen (%s)" % (mod.relpath, mod.parse_error))
    modules = sorted(modules, key=lambda m: (subsystem_of(m.relpath), m.relpath))

    # subsystemen
    used_subsystems = Counter(subsystem_of(m.relpath) for m in modules)
    for sub in SUBSYSTEM_LABELS:
        if not used_subsystems.get(sub):
            continue
        nodes.append(node("subsystem", sub, label=SUBSYSTEM_LABELS[sub],
                          modules=used_subsystems[sub]))

    # modules
    external_use = defaultdict(set)
    for mod in modules:
        internal, external = [], []
        deferred = []
        for target, names, ext_name, late in import_edges(mod, by_path, by_name):
            if target:
                internal.append({
                    "module": target.split("module:", 1)[1],
                    "names": clip(names, 8),
                })
                if late:
                    deferred.append(target.split("module:", 1)[1])
            elif ext_name and ext_name != "__future__":
                external.append(ext_name)
                external_use[ext_name].add(mod.relpath)
        subsystems = subsystem_of(mod.relpath)
        nodes.append(node(
            "module", mod.relpath, label=os.path.basename(mod.relpath),
            path=mod.relpath, subsystem=subsystems, lines=mod.lines, doc=mod.doc,
            public=[name for name, _line, _doc in mod.functions],
            classes=[name for name, _line, _methods in mod.classes],
            constants=clip([name for name, _line in mod.constants], 10),
            imports=internal, external=sorted(set(external)),
            deferred=sorted(set(deferred)),
            parse_error=mod.parse_error,
            entry=mod.relpath in ("server.py", "run.sh", "mkbundle.py", "mkapp.py"),
        ))
        edges.append(edge("subsystem:%s" % subsystems, mod.id, "contains"))

    # import- en aanroep-relaties
    relations = {}
    for mod in modules:
        for target, names, _ext, late in import_edges(mod, by_path, by_name):
            if not target or target == mod.id:
                continue
            entry = relations.setdefault((mod.id, target), {"names": set(), "calls": set(),
                                                           "deferred": False})
            entry["names"].update(names)
            if late:
                entry["deferred"] = True
    for mod in modules:
        for scope, call, target in mod.calls:
            entry = relations.setdefault((mod.id, target), {"names": set(), "calls": set(),
                                                           "deferred": False})
            entry["calls"].add("%s -> %s" % (scope, call))
    for (source, target), entry in sorted(relations.items()):
        edges.append(edge(source, target, "imports" if entry["names"] or not entry["calls"] else "calls",
                          names=clip(sorted(entry["names"]), 10),
                          calls=clip(sorted(entry["calls"]), 30),
                          deferred=entry["deferred"],
                          weight=max(1, len(entry["calls"]) or len(entry["names"]))))

    # globale namen voor handlers
    global_aliases = {}
    if server_mod is not None:
        global_aliases = {name: target for name, target in server_mod.aliases.items()}

    # endpoints
    class_index = {}
    for mod in modules:
        for name, _line, _methods in mod.classes:
            class_index.setdefault(name, mod.relpath)
    app_calls, app_attrs = app_method_graph(server_mod, class_index) if server_mod else ({}, {})
    endpoint_keys = {}
    for ep in endpoints:
        endpoint_keys.setdefault(canonical(ep["path"]), []).append(ep["method"])
        key = "%s %s" % (ep["method"], ep["path"])
        handler = ep["handler"]
        targets = resolve_handler_calls(handler, app_calls, app_attrs, global_aliases) if handler else set()
        nodes.append(node(
            "endpoint", key, label="%s %s" % (ep["method"], ep["path"]),
            path=ep["path"], method=ep["method"], handler=handler,
            guards=ep["guards"], errors=ep["errors"], line=ep.get("line"),
            source=ep.get("source", "server.py"),
            modules=sorted({global_aliases[t.split(".")[0]].split("module:", 1)[1]
                            for t in targets if t.split(".")[0] in global_aliases}),
        ))
        resolved = sorted(t for t in targets if t.split(".")[0] in global_aliases)
        if resolved:
            by_module = defaultdict(list)
            for item in resolved:
                by_module[item.split(".")[0]].append(item)
            for module_name, items in by_module.items():
                # alleen modules die echt bestaan
                module_mod = by_name.get(module_name)
                if module_mod is None:
                    continue
                edges.append(edge(
                    "module:%s" % module_mod.relpath,
                    "endpoint:%s" % key, "serves",
                    calls=clip(sorted(items), 12),
                ))

    # tabellen
    for name, columns in sorted(tables.items()):
        readers, writers = [], []
        for relpath, (reads, writes) in usage.items():
            if any(item[0] == name for item in reads):
                readers.append(relpath)
            if any(item[0] == name for item in writes):
                writers.append(relpath)
        nodes.append(node("table", name, label=name, columns=columns,
                          readers=sorted(readers), writers=sorted(writers)))
        for relpath, (reads, writes) in usage.items():
            for table, hits in reads:
                if table == name:
                    edges.append(edge("module:%s" % relpath, "table:%s" % name, "reads", weight=hits))
            for table, hits in writes:
                if table == name:
                    edges.append(edge("module:%s" % relpath, "table:%s" % name, "writes", weight=hits))

    # tests
    test_nodes = [m for m in modules if m.relpath.startswith("tests/")]
    for mod in test_nodes:
        source = mod.source
        count = len(re.findall(r"^\s*def test_", source, re.M))
        if not count:
            # tests/__init__.py en de bouwers (flp_builder.py) zijn geen tests
            continue
        nodes.append(node("test", mod.relpath, label=os.path.basename(mod.relpath),
                          path=mod.relpath, lines=mod.lines, tests=count,
                          subsystem="tests", doc=mod.doc))
        covered = []
        for target, _names, _ext, _late in import_edges(mod, by_path, by_name):
            if target:
                covered.append(target)
        stem = os.path.splitext(os.path.basename(mod.relpath))[0].replace("test_", "")
        guess = by_name.get(stem)
        if guess is not None:
            covered.append(guess.id)
        for target in sorted(set(covered)):
            if target.startswith("module:tests/"):
                continue
            edges.append(edge("test:%s" % mod.relpath, target, "tests"))

    # frontend
    web_files = [path for path in other_files if path.startswith("web/")]
    infos, matched, raw_calls = collect_frontend(root, web_files, endpoint_keys)
    for relpath, info in sorted(infos.items()):
        nodes.append(node("frontend", relpath, label=os.path.basename(relpath),
                          path=relpath, lines=info["lines"], subsystem="ui",
                          doc="UI-bestand zonder buildstap" if relpath.endswith((".js", ".css"))
                          else "UI-markup"))
        edges.append(edge("subsystem:ui", "frontend:%s" % relpath, "contains"))
        for src in info["scripts"]:
            target = "web/" + src.lstrip("/")
            if target in infos:
                edges.append(edge("frontend:%s" % relpath, "frontend:%s" % target, "loads"))
    served = set()
    for relpath, paths in matched.items():
        for path, count in paths.items():
            candidates = [ep for ep in endpoints if canonical(ep["path"]) == canonical(path)]
            if not candidates:
                warnings.append("%s roept %s aan, maar die route staat niet in server.py" % (relpath, path))
                continue
            for ep in candidates:
                key = "%s %s" % (ep["method"], ep["path"])
                edges.append(edge("frontend:%s" % relpath, "endpoint:%s" % key, "calls",
                                  weight=count))
                served.add(key)

    # documentatie
    for relpath in ("README.md", "ROADMAP.md"):
        full = os.path.join(root, relpath)
        if not os.path.exists(full):
            continue
        source = read(full)
        title = next((line.lstrip("# ").strip() for line in source.splitlines()
                      if line.startswith("# ")), relpath)
        nodes.append(node("doc", relpath, label=relpath, path=relpath,
                          subsystem="docs", lines=source.count("\n") + 1, title=title,
                          doc="handgeschreven; de graph vult dit aan"))
        edges.append(edge("subsystem:docs", "doc:%s" % relpath, "contains"))

    # externe libraries
    stdlib = getattr(sys, "stdlib_module_names", STDLIB_FALLBACK)
    for name, users in sorted(external_use.items()):
        if len(users) == 1 and name in stdlib:
            continue
        nodes.append(node("external", name, label=name,
                          third_party="yes" if name not in stdlib else "no",
                          users=sorted(users)))
        for relpath in sorted(users):
            edges.append(edge("module:%s" % relpath, "external:%s" % name, "uses"))

    # entry points als proces
    graph = {
        "meta": {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "root": os.path.basename(root.rstrip(os.sep)),
            "tool": "scan_graph.py",
            "version": TOOL_VERSION,
            "python": sys.version.split()[0],
            "files": len(py_files) + len(other_files),
            "warnings": warnings,
        },
        "nodes": nodes,
        "edges": edges,
        "stats": {},
    }
    graph["stats"] = summarise(graph, modules, endpoints, tables)
    return graph, modules, endpoints, tables, usage, served, infos, raw_calls


def summarise(graph, modules, endpoints, tables):
    kinds = Counter(item["kind"] for item in graph["nodes"])
    edges = Counter(item["kind"] for item in graph["edges"])
    total_lines = sum(mod.lines for mod in modules)
    tests = sum(1 for item in graph["nodes"] if item["kind"] == "test")
    test_funcs = sum(item.get("tests", 0) for item in graph["nodes"] if item["kind"] == "test")
    return {
        "nodes": len(graph["nodes"]),
        "edges": len(graph["edges"]),
        "node_kinds": dict(sorted(kinds.items())),
        "edge_kinds": dict(sorted(edges.items())),
        "python_modules": len(modules),
        "python_lines": total_lines,
        "endpoints": len(endpoints),
        "tables": len(tables),
        "test_files": tests,
        "test_functions": test_funcs,
    }


# -- afgeleide analyses -----------------------------------------------------
def find_cycles(modules, by_path, by_name):
    graph = defaultdict(set)
    for mod in modules:
        for target, _names, _ext, _late in import_edges(mod, by_path, by_name):
            if target and target != mod.id:
                graph[mod.id].add(target)
    index = {}
    low = {}
    stack = []
    on_stack = set()
    cycles = []
    counter = [0]

    def strongconnect(start):
        work = [(start, iter(sorted(graph.get(start, ()))))]
        index[start] = low[start] = counter[0]
        counter[0] += 1
        stack.append(start)
        on_stack.add(start)
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]
                    counter[0] += 1
                    stack.append(w)
                    on_stack.add(w)
                    work.append((w, iter(sorted(graph.get(w, ())))))
                    advanced = True
                    break
                if w in on_stack:
                    low[v] = min(low[v], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                component = []
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    component.append(w)
                    if w == v:
                        break
                if len(component) > 1:
                    cycles.append(sorted(component))
    for name in list(graph):
        if name not in index:
            strongconnect(name)
    return cycles


def untested_modules(modules, graph):
    covered = set()
    for item in graph["edges"]:
        if item["kind"] == "tests":
            covered.add(item["target"])
    result = []
    for mod in modules:
        if mod.relpath.startswith("tests/"):
            continue
        if mod.id not in covered:
            result.append(mod.relpath)
    return sorted(result)


# -- markdown ---------------------------------------------------------------
def ref_id(ref, known, extra_kinds=("module", "frontend", "test")):
    """Node-id voor een verwijzing uit architecture.json/decisions.json."""
    for kind in extra_kinds:
        candidate = "%s:%s" % (kind, ref)
        if candidate in known:
            return candidate
    return None


def _fmt_doc(text, fallback="_(geen docstring)_", short=False):
    if not text:
        return fallback
    text = " ".join(text.split())
    if not short or len(text) <= 260:
        return text
    cut = text[:260]
    for mark in (". ", "; "):
        position = cut.rfind(mark)
        if position > 90:
            return cut[:position + 1].rstrip()
    return cut.rsplit(" ", 1)[0].rstrip(",;:") + "…"


def write_markdown(graph, modules, endpoints, tables, usage, served, decisions, flows,
                   processes, subsystems, cycles, untested, out_path):
    by_id = {item["id"]: item for item in graph["nodes"]}
    importer = defaultdict(set)
    imported = defaultdict(set)
    call_detail = defaultdict(list)
    for item in graph["edges"]:
        if item["kind"] in ("imports", "calls"):
            importer[item["target"]].add(item["source"])
            imported[item["source"]].add(item["target"])
            if item.get("calls"):
                call_detail[item["source"]].extend(item["calls"])
    endpoints_by_module = defaultdict(list)
    for item in graph["edges"]:
        if item["kind"] == "serves":
            endpoints_by_module[item["target"]].append(item["source"])
    served_by = defaultdict(list)
    for item in graph["edges"]:
        if item["kind"] == "serves":
            served_by[item["target"]].append(item["source"])
    clients = defaultdict(list)
    for item in graph["edges"]:
        if item["kind"] == "calls" and item["source"].startswith("frontend:"):
            clients[item["target"]].append(item["source"])
    tests_for = defaultdict(list)
    for item in graph["edges"]:
        if item["kind"] == "tests":
            tests_for[item["target"]].append(item["source"])
    decisions_for = defaultdict(list)
    for decision in decisions:
        for ref in decision.get("modules", []):
            target = ref_id(ref, by_id)
            if target:
                decisions_for[target].append(decision["id"])

    stats = graph["stats"]
    lines = []
    add = lines.append

    add("# Knowledge graph — Scanur")
    add("")
    add("> Automatisch gegenereerd uit de code op **%s** door `knowledge-graph/scan_graph.py`."
        % graph["meta"]["generated_at"].replace("T", " "))
    add("> Verversen: `python3 knowledge-graph/scan_graph.py` of de **Refresh**-knop in de viewer.")
    add("> Handgeschreven en dus bewaard bij een refresh: `knowledge-graph/decisions.json` en "
        "`knowledge-graph/architecture.json`.")
    add("")
    add("Dit bestand is de leesbare kant van `graph.json`. Gebruik het als kaart voordat je code "
        "aanraakt: het zegt welke module waarvoor bestaat, wie op wie leunt, welke HTTP-route waar "
        "landt, wie welke tabel schrijft en waarom het zo gebouwd is.")
    add("")
    add("## Hoe je dit gebruikt (voor een agent)")
    add("")
    add("Node-id's zijn stabiel en uniek: `module:indexer.py`, `endpoint:GET /api/projects`, "
        "`table:projects`, `test:tests/test_indexer.py`, `decision:D03`, `subsystem:index`. "
        "Noem ze letterlijk in een bericht of commit, dan bedoelen twee agents hetzelfde ding.")
    add("")
    add("1. **Zoek je ingang.** Kies de module in de kaart hieronder; elk kopje heeft dezelfde "
        "velden, dus je kunt ze vergelijken.")
    add("2. **Volg de pijlen.** `Importeert` = leunt op, `Wordt gebruikt door` = raakt jouw "
        "wijziging. Een wijziging in een bladmodule is lokaal; in `indexer.py` of `server.py` "
        "raakt hij bijna alles.")
    add("3. **Lees de beslissingen** onderaan voordat je iets 'opschoont' dat expres zo is "
        "(geen framework, geen dependencies, zelfde-origin-controle, scan buiten het serverproces).")
    add("4. **Check de invarianten** die bij die beslissing staan; die zijn de contracten tussen "
        "modules.")
    add("5. **Ververs na je wijziging** met de knop of het commando, zodat de volgende agent "
        "dezelfde kaart ziet.")
    add("")
    add("### Machinesgewijs")
    add("")
    add("```bash")
    add("jq -r '.nodes[] | select(.kind==\"module\") | .id' knowledge-graph/graph.json")
    add("jq -r '.edges[] | select(.kind==\"serves\") | .source + \" -> \" + .target' knowledge-graph/graph.json")
    add("jq -r '.edges[] | select(.kind==\"writes\") | .source + \" -> \" + .target' knowledge-graph/graph.json")
    add("```")
    add("")
    add("Elke rand heeft `source`, `target` en `kind`; `imports`/`calls`/`serves` hebben een "
        "`calls`-lijst met de functieparen, SQL-randen een `weight` (aantal treffers).")
    add("")
    add("## Kerncijfers")
    add("")
    add("| | |")
    add("|---|---|")
    add("| Python-modules | %d (%s regels) |" % (stats["python_modules"], format(stats["python_lines"], ",d")))
    add("| HTTP-endpoints | %d |" % stats["endpoints"])
    add("| SQLite-tabellen | %d |" % stats["tables"])
    add("| Testbestanden | %d met %d testfuncties |" % (stats["test_files"], stats["test_functions"]))
    add("| Nodes / randen | %d / %d |" % (stats["nodes"], stats["edges"]))
    add("")
    add("Verdeling per node-soort: " + ", ".join(
        "`%s` %d" % (kind, count) for kind, count in stats["node_kinds"].items()) + ".")
    add("")
    if graph["meta"]["warnings"]:
        add("### Aandachtspunten uit de laatste scan")
        add("")
        for warning in graph["meta"]["warnings"]:
            add("- %s" % warning)
        add("")

    add("## Lagen en subsystemen")
    add("")
    add("| Subsystem | Modules | Wat het doet |")
    add("|---|---|---|")
    for sub in subsystems:
        add("| `%s` — %s | %d | %s |" % (
            sub["id"], sub.get("label") or SUBSYSTEM_LABELS.get(sub["id"], sub["id"]),
            len({item.get("path") or item["id"] for item in graph["nodes"]
                 if item.get("subsystem") == sub["id"]}),
            _fmt_doc(sub.get("summary", ""), "—", short=True)))
    add("")
    add("De richting van de afhankelijkheden is bewust één kant op: `web/` praat alleen met "
        "`server.py` via HTTP, `server.py` praat met de domeinmodules, en de domeinmodules "
        "praten met de database of met een los proces. Geen enkele domeinmodule importeert "
        "`server.py`.")
    add("")

    add("## Runtime: welke processen praten met elkaar")
    add("")
    for process in processes:
        add("### %s — `%s`" % (process["label"], process.get("id", "")))
        add("")
        add(_fmt_doc(process.get("summary", ""), ""))
        add("")
        if process.get("command"):
            add("```bash")
            add(process["command"])
            add("```")
            add("")
        if process.get("modules"):
            add("Modules: " + ", ".join("`%s`" % m for m in process["modules"]))
            add("")
        if process.get("notes"):
            add(process["notes"])
            add("")

    if flows:
        add("## Stromen (wie roept wie)")
        add("")
        for flow in flows:
            add("### %s" % flow["label"])
            add("")
            if flow.get("summary"):
                add(_fmt_doc(flow["summary"]))
                add("")
            for step in flow.get("steps", []):
                add("%d. %s" % (flow["steps"].index(step) + 1, step))
            add("")

    add("## Modulekaart")
    add("")
    add("Per module: wat hij is, waar hij op leunt, wie hem gebruikt, welke endpoints erop "
        "landen en welke beslissing erachter zit.")
    add("")
    current = None
    for mod in modules:
        sub = subsystem_of(mod.relpath)
        if sub != current:
            current = sub
            add("### %s" % SUBSYSTEM_LABELS.get(sub, sub))
            add("")
        item = by_id.get(mod.id, {})
        add("#### `%s`" % mod.relpath)
        add("")
        add("*%s* — %d regels" % (_fmt_doc(mod.doc, short=True), mod.lines))
        add("")
        adds = []
        deps = sorted(x.split("module:", 1)[1] for x in imported.get(mod.id, ()))
        users = sorted(x.split("module:", 1)[1] for x in importer.get(mod.id, ()))
        if deps:
            adds.append("- **Importeert**: " + ", ".join("`%s`" % d for d in deps))
        if users:
            adds.append("- **Wordt gebruikt door**: " + ", ".join("`%s`" % u for u in users))
        if item.get("external"):
            adds.append("- **Extern**: " + ", ".join("`%s`" % e for e in item["external"]))
        public = item.get("public") or []
        if public:
            adds.append("- **Functies** (%d): " % len(public) + ", ".join(
                "`%s`" % name for name in clip(public, 12)))
        classes = item.get("classes") or []
        if classes:
            adds.append("- **Klassen**: " + ", ".join("`%s`" % c for c in classes))
        if usage.get(mod.relpath):
            reads, writes = usage[mod.relpath]
            if reads:
                adds.append("- **Leest**: " + ", ".join(
                    "`%s`%s" % (name, "" if hits < 2 else " ×%d" % hits) for name, hits in sorted(reads)))
            if writes:
                adds.append("- **Schrijft**: " + ", ".join(
                    "`%s`%s" % (name, "" if hits < 2 else " ×%d" % hits) for name, hits in sorted(writes)))
        eps = sorted({x.split("endpoint:", 1)[1] for x in served_by.get(mod.id, ())})
        if eps:
            adds.append("- **Endpoints**: " + ", ".join("`%s`" % e for e in clip(eps, 10)))
        tests = sorted(x.split("test:", 1)[1] for x in tests_for.get(mod.id, ()))
        if tests:
            adds.append("- **Tests**: " + ", ".join("`%s`" % t for t in tests))
        elif not mod.relpath.startswith("tests/"):
            adds.append("- **Tests**: _geen_")
        if decisions_for.get(mod.id):
            adds.append("- **Beslissingen**: " + ", ".join(
                "`%s`" % d for d in sorted(set(decisions_for[mod.id]))))
        lines.extend(adds)
        add("")

    add("## API-oppervlak")
    add("")
    add("Elke route uit de dispatcher in `server.py`, met de `App`-methode die hem afhandelt, "
        "de modules die hij aanraakt en de poortwachters die hij afdwingt.")
    add("")
    add("| Route | App-methode | Modules | Poortwachter | Fouten |")
    add("|---|---|---|---|---|")
    for ep in endpoints:
        key = "%s %s" % (ep["method"], ep["path"])
        node_ = by_id.get("endpoint:%s" % key, {})
        target_modules = sorted({
            item["source"].split("module:", 1)[1]
            for item in graph["edges"]
            if item["kind"] == "serves" and item["target"] == "endpoint:%s" % key
        })
        add("| `%s` | `%s` | %s | %s | %s |" % (
            key.replace("<digit>", "<id>"),
            ep["handler"] or "—",
            ", ".join("`%s`" % m for m in clip(target_modules, 4)) or "—",
            ", ".join(ep["guards"]) or "—",
            ", ".join(str(code) for code in ep["errors"]) or "—",
        ))
    add("")
    if served:
        missing = [ep for ep in endpoints
                   if "%s %s" % (ep["method"], ep["path"]) not in served]
        if missing:
            add("Routes die de UI niet aanroept (bedoeld voor externe tools, tests of "
                "de meegeleverde scripts): " + ", ".join(
                    "`%s %s`" % (ep["method"], ep["path"]) for ep in missing[:12]) + ".")
            add("")

    add("## Datamodel")
    add("")
    add("Het schema staat in `indexer.py` (`SCHEMA`) en wordt bij het starten aangevuld met "
        "`init_db()`/`_migrate()`; een nieuwe kolom hoort daar én in de migratie te staan.")
    add("")
    add("| Tabel | Kolommen | Leest | Schrijft |")
    add("|---|---|---|---|")
    for name, columns in sorted(tables.items()):
        readers, writers = [], []
        for item in graph["edges"]:
            if item["kind"] == "reads" and item["target"] == "table:%s" % name:
                readers.append(item["source"].split("module:", 1)[1])
            if item["kind"] == "writes" and item["target"] == "table:%s" % name:
                writers.append(item["source"].split("module:", 1)[1])
        add("| `%s` | %s | %s | %s |" % (
            name, ", ".join(columns[:8]) + ("…" if len(columns) > 8 else ""),
            ", ".join("`%s`" % r for r in sorted(set(readers))) or "—",
            ", ".join("`%s`" % w for w in sorted(set(writers))) or "—"))
    add("")

    add("## Frontend → API")
    add("")
    add("`web/app.js` is één script zonder buildstap en roept de API via de `api()`-helper aan. "
        "Deze tabel is de brug tussen een UI-wijziging en een serverwijziging.")
    add("")
    add("| Bestand | Endpoint |")
    add("|---|---|")
    for item in graph["edges"]:
        if item["kind"] == "calls" and item["source"].startswith("frontend:"):
            add("| `%s` | `%s` |" % (
                item["source"].split("frontend:", 1)[1],
                item["target"].split("endpoint:", 1)[1].replace("<digit>", "<id>")))
    add("")

    add("## Architectuurbeslissingen")
    add("")
    add("Dit is het deel dat niet uit de code te lezen is: waarom het zo is, en wat je niet "
        "mag breken. De lijst staat in `knowledge-graph/decisions.json`; een refresh laat hem "
        "staan en controleert alleen of de genoemde modules nog bestaan.")
    add("")
    for decision in decisions:
        add("### `%s` — %s" % (decision["id"], decision["title"]))
        add("")
        add("**Waarom.** " + _fmt_doc(decision.get("rationale", "")))
        add("")
        if decision.get("modules"):
            bad = [m for m in decision["modules"] if ref_id(m, by_id) is None]
            refs = ", ".join("`%s`" % m for m in decision["modules"])
            add("**Raakt.** " + refs + ("  ⚠️ _bestaat niet meer: %s_" % ", ".join(bad) if bad else ""))
            add("")
        if decision.get("invariants"):
            add("**Invarianten.**")
            add("")
            for invariant in decision["invariants"]:
                add("- " + invariant)
            add("")
        if decision.get("sources"):
            add("**Bron.** " + ", ".join(decision["sources"]))
            add("")

    add("## Tests en verificatie")
    add("")
    add("```bash")
    add("python3 -m unittest discover -s tests          # hele suite")
    add("python3 -m unittest tests.test_server -v       # één bestand")
    add("```")
    add("")
    add("| Test | Dekt | Testfuncties |")
    add("|---|---|---|")
    for item in graph["nodes"]:
        if item["kind"] != "test":
            continue
        covers = sorted({
            edge_["target"].split("module:", 1)[1]
            for edge_ in graph["edges"]
            if edge_["kind"] == "tests" and edge_["source"] == item["id"]
        })
        add("| `%s` | %s | %d |" % (
            item.get("path", item["key"]),
            ", ".join("`%s`" % c for c in covers) or "—",
            item.get("tests", 0)))
    add("")
    if untested:
        add("Modules zonder eigen testbestand: " + ", ".join("`%s`" % m for m in untested) + ".")
        add("")
    if cycles:
        add("### Cyclische imports")
        add("")
        for cycle in cycles:
            add("- " + " → ".join("`%s`" % c.split("module:", 1)[1] for c in cycle))
        add("")
    else:
        add("Geen cyclische imports tussen modules.")
        add("")

    add("## Spelregels bij een wijziging")
    add("")
    add("Afgeleid uit de code en de beslissingen hierboven; dit is de checklist die twee agents "
        "hetzelfde laat bedoelen.")
    add("")
    add("1. **Nieuwe route** → een tak in `Handler.do_GET`/`do_POST`, een `App`-methode, en "
        "`_same_origin()` bij alles wat schrijft of een lokaal programma start. Zet de UI-aanroep "
        "in `web/app.js` via `api()`.")
    add("2. **Nieuwe kolom** → `SCHEMA` in `indexer.py` én `_migrate()`; bestaande indexen mogen "
        "niet stuk. Nieuwe tabel idem.")
    add("3. **Nieuwe module** → geen import van `server.py`, geen UI-code, geen netwerk. "
        "Plaats hem in het juiste subsysteem in `scan_graph.py`.")
    add("4. **Lang werk** → niet in het HTTP-verzoek: een worker via `scan_manager.py` "
        "(scans) of `render_jobs.py` (renders), met voortgang in een statusbestand.")
    add("5. **Bestand aanraken** → alleen lezen, of via de prullenbak in `cleanup.py`; nooit "
        "stilzwijgend verplaatsen of overschrijven.")
    add("6. **Nieuwe dependency** → eerst zonder kunnen; de app draait met de standaardbibliotheek "
        "(de engine is de enige uitzondering, zie `requirements-engine.txt`).")
    add("7. **Nieuwe beslissing** → voeg hem toe aan `decisions.json` met reden en invarianten, "
        "ververs daarna de graph.")
    add("8. **Klaar** → `python3 -m unittest discover -s tests` en de graph verversen.")
    add("")

    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines).rstrip() + "\n")
    return len(lines)


# -- main -------------------------------------------------------------------
def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    root = DEFAULT_ROOT
    out_dir = HERE
    quiet = False
    for index, arg in enumerate(argv):
        if arg == "--root" and index + 1 < len(argv):
            root = os.path.abspath(argv[index + 1])
        elif arg == "--out" and index + 1 < len(argv):
            out_dir = os.path.abspath(argv[index + 1])
        elif arg == "--quiet":
            quiet = True
        elif arg in ("-h", "--help"):
            print(__doc__)
            print("gebruik: scan_graph.py [--root MAP] [--out MAP] [--quiet]")
            return 0
    root = os.path.abspath(root)

    architecture = load_json(os.path.join(HERE, "architecture.json"), {})
    decisions = load_json(os.path.join(HERE, "decisions.json"), [])
    if isinstance(decisions, dict):
        decisions = decisions.get("decisions", [])

    graph, modules, endpoints, tables, usage, served, infos, raw_calls = build_graph(root)
    by_path, by_name = resolve_module_ids(modules)
    cycles = find_cycles(modules, by_path, by_name)
    untested = untested_modules(modules, graph)

    # processen uit architecture.json als nodes + randen
    processes = architecture.get("processes", [])
    subsystems = architecture.get("subsystems", [])
    flows = architecture.get("flows", [])
    known = {item["id"] for item in graph["nodes"]}
    for process in processes:
        pid = "process:%s" % process["id"]
        graph["nodes"].append(node("process", process["id"],
                                   label=process.get("label", process["id"]),
                                   summary=process.get("summary", ""),
                                   command=process.get("command", "")))
        for module in process.get("modules", []):
            target = ref_id(module, known)
            if target:
                graph["edges"].append(edge(pid, target, "runs"))
            else:
                graph["meta"]["warnings"].append(
                    "architecture.json noemt %s, maar dat bestand bestaat niet" % module)
    # beslissingen als nodes
    for decision in decisions:
        did = "decision:%s" % decision["id"]
        graph["nodes"].append(node("decision", decision["id"],
                                   label="%s — %s" % (decision["id"], decision["title"]),
                                   title=decision["title"],
                                   status=decision.get("status", "actief"),
                                   rationale=decision.get("rationale", ""),
                                   invariants=decision.get("invariants", []),
                                   modules=decision.get("modules", []),
                                   sources=decision.get("sources", [])))
        for module in decision.get("modules", []):
            target = ref_id(module, known)
            if target:
                graph["edges"].append(edge(did, target, "applies-to"))
            else:
                graph["meta"]["warnings"].append(
                    "decisions.json %s noemt %s, maar dat bestand bestaat niet meer"
                    % (decision["id"], module))
        for sub in decision.get("subsystems", []):
            target = "subsystem:%s" % sub
            if target in known:
                graph["edges"].append(edge(did, target, "applies-to"))

    graph["stats"] = summarise(graph, modules, endpoints, tables)
    graph["stats"]["decisions"] = len(decisions)
    graph["stats"]["processes"] = len(processes)
    graph["architecture"] = {
        "flows": flows,
        "processes": processes,
        "subsystems": subsystems,
    }

    os.makedirs(out_dir, exist_ok=True)
    json_path = os.path.join(out_dir, GRAPH_JSON)
    with open(json_path, "w", encoding="utf-8") as handle:
        json.dump(graph, handle, indent=1, ensure_ascii=False, sort_keys=False)

    md_path = os.path.join(out_dir, GRAPH_MD)
    write_markdown(graph, modules, endpoints, tables, usage, served, decisions, flows,
                   processes, subsystems, cycles, untested, md_path)

    if not quiet:
        stats = graph["stats"]
        print("graph: %d nodes, %d randen, %d modules, %d endpoints, %d tabellen"
              % (stats["nodes"], stats["edges"], stats["python_modules"],
                 stats["endpoints"], stats["tables"]))
        print("geschreven: %s" % os.path.relpath(json_path))
        print("geschreven: %s" % os.path.relpath(md_path))
        for warning in graph["meta"]["warnings"]:
            print("  ! %s" % warning)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
