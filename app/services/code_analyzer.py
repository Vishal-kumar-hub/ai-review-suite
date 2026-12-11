"""
Code review engine.

Layer 1 - rule-based static analysis (always runs, works offline):
    * Python:  built-in `ast` module + regex rules
    * Java / C / JavaScript: regex rules, bracket matching, loop analysis
Layer 2 - optional Claude review (runs only when an API key is configured).
"""
import ast
import json
import logging
import re

logger = logging.getLogger(__name__)

SEVERITY_WEIGHT = {"critical": 25, "high": 15, "medium": 8, "low": 3}
SEVERITY_ORDER = ["low", "medium", "high", "critical"]
VALID_TYPES = {"syntax", "bug", "security", "performance", "quality"}


def _issue(kind, severity, line, title, description, suggestion, source="rules"):
    """Every finding in the app has exactly this shape."""
    return {
        "type": kind,
        "severity": severity,
        "line": line,
        "title": title,
        "description": description,
        "suggestion": suggestion,
        "source": source,
    }


# ===========================================================================
# 1. REGEX RULES
# ===========================================================================
def _rule(kind, severity, languages, pattern, title, description, suggestion, flags=0):
    return {
        "kind": kind,
        "severity": severity,
        "languages": languages,  # a set of languages, or None for all
        "regex": re.compile(pattern, flags),
        "title": title,
        "description": description,
        "suggestion": suggestion,
    }


_SQL = r"(?:select\b[^\n]*?\bfrom|insert\s+into|update\b[^\n]*?\bset|delete\s+from)\b"
SQL_CONCAT = r"[\"'][^\n]*\b" + _SQL + r"[^\n]*[\"']\s*(?:\+|%\s*[\(\w]|\.format\s*\()"
SQL_TEMPLATE = r"(?:\b[rRfF]{1,2}[\"']|`)[^\n]*\b" + _SQL + r"[^\n]*\{"

SECRET_NAMES = (
    r"\w*(?:password|passwd|pwd|secret|api_?key|access_?key|auth_?token|"
    r"access_?token|private_?key)\w*"
)

RULES = [
    # ------------------------------ SECURITY ------------------------------
    _rule("security", "critical", {"python"}, r"(?<![.\w])eval\s*\(",
          "Use of eval()",
          "eval() runs any text as code. If part of that text comes from a user, an attacker can execute commands on your system.",
          "Remove eval(). Use ast.literal_eval() to read Python data."),
    _rule("security", "critical", {"javascript"}, r"\beval\s*\(",
          "Use of eval()",
          "eval() runs any text as code. If part of that text comes from a user, an attacker can run their own script.",
          "Remove eval(). Use JSON.parse() to read data."),
    _rule("security", "critical", {"python"}, r"(?<![.\w])exec\s*\(",
          "Use of exec()",
          "exec() runs arbitrary Python code and is a common remote-code-execution hole.",
          "Replace exec() with explicit function calls or a dispatch dictionary."),
    _rule("security", "high", {"javascript"}, r"\bnew\s+Function\s*\(",
          "Dynamic code with new Function()",
          "new Function() compiles a string into code, which has the same risks as eval().",
          "Use normal functions and pass data as arguments."),
    _rule("security", "high", {"python"}, r"\bpickle\.loads?\s*\(",
          "Unsafe deserialization (pickle)",
          "Loading pickle data from an untrusted source can execute arbitrary code.",
          "Use JSON for data exchange, or only unpickle data you created yourself."),
    _rule("security", "high", {"python"},
          r"\bos\.(?:system|popen)\s*\(|\bsubprocess\.\w+\([^)]*shell\s*=\s*True",
          "Shell command execution",
          "Running shell commands with user-influenced text allows command injection.",
          "Use subprocess.run([...], shell=False) with a list of arguments."),
    _rule("security", "medium", {"python"}, r"\byaml\.load\s*\((?![^)]*SafeLoader)",
          "Unsafe yaml.load()",
          "yaml.load() can construct arbitrary Python objects from untrusted YAML.",
          "Use yaml.safe_load() instead."),
    _rule("security", "high", {"python"}, r"verify\s*=\s*False",
          "TLS certificate verification disabled",
          "With verify=False, an attacker on the network can impersonate the server.",
          "Remove verify=False so certificates are checked."),
    _rule("security", "medium", {"python"}, r"\.run\s*\([^)]*debug\s*=\s*True",
          "Debug mode enabled",
          "Flask debug mode exposes an interactive console that lets attackers run code.",
          "Set debug=False in production."),
    _rule("security", "high", None, r"(?i)" + SECRET_NAMES + r"[\"']?\s*[:=]\s*[\"'][^\"'\s]{3,}[\"']",
          "Hardcoded password or secret",
          "Credentials written in source code leak through version control and shared files.",
          "Load secrets from environment variables or a secrets manager."),
    _rule("security", "critical", None, SQL_CONCAT,
          "Possible SQL injection (string building)",
          "A SQL query is built by joining text together. A user can type SQL into the input and change the query.",
          "Use parameterized queries, for example cursor.execute('... WHERE id = ?', (user_id,))."),
    _rule("security", "critical", {"python", "javascript"}, SQL_TEMPLATE,
          "Possible SQL injection (f-string / template)",
          "Values are inserted straight into a SQL string, which allows SQL injection.",
          "Pass values as query parameters instead of formatting them into the SQL text."),
    _rule("security", "medium", None,
          r"hashlib\.(?:md5|sha1)\s*\(|getInstance\s*\(\s*[\"'](?:md5|sha-?1)[\"']|createHash\s*\(\s*[\"'](?:md5|sha1)[\"']",
          "Weak hash algorithm (MD5 / SHA-1)",
          "MD5 and SHA-1 are broken for security purposes such as passwords and signatures.",
          "Use SHA-256 or better. For passwords use bcrypt, scrypt, or argon2.", re.I),
    _rule("security", "critical", {"c"}, r"\bgets\s*\(",
          "Use of gets()",
          "gets() cannot limit how much it reads, so it always allows a buffer overflow. It was removed from the C standard.",
          "Use fgets(buffer, sizeof(buffer), stdin)."),
    _rule("security", "high", {"c"}, r"(?<![\w.])(?:strcpy|strcat|sprintf|vsprintf)\s*\(",
          "Unbounded string function",
          "These functions do not check the destination size and can overflow the buffer.",
          "Use snprintf(), strncpy(), or strncat() with the buffer size."),
    _rule("security", "high", {"c"}, r"\bscanf\s*\(\s*\"[^\"]*%s",
          "scanf with %s and no width",
          "scanf(\"%s\") reads without a limit and can overflow the buffer.",
          "Add a width, for example scanf(\"%9s\", buf) for a 10-byte buffer."),
    _rule("security", "high", {"c"}, r"\bprintf\s*\(\s*[A-Za-z_]\w*\s*\)",
          "Format string vulnerability",
          "Passing a variable directly as the format string lets an attacker read or write memory using %x or %n.",
          "Use printf(\"%s\", variable)."),
    _rule("security", "medium", {"c"}, r"\bsystem\s*\(",
          "Use of system()",
          "system() starts a shell, so any user-controlled text can become a command.",
          "Avoid system(). Use execv() with a fixed argument list."),
    _rule("security", "high", {"java"}, r"Runtime\.getRuntime\(\)\.exec\s*\(",
          "Command execution",
          "Running external commands with user-influenced text allows command injection.",
          "Use ProcessBuilder with a fixed argument list and validate inputs."),
    _rule("security", "high", {"java"}, r"\bnew\s+ObjectInputStream\s*\(",
          "Unsafe Java deserialization",
          "Deserializing untrusted data can lead to remote code execution.",
          "Use JSON, or apply an ObjectInputFilter allow-list."),
    _rule("security", "medium", {"javascript"}, r"\.innerHTML\s*=(?!=)",
          "XSS risk with innerHTML",
          "Assigning text to innerHTML can run attacker-supplied scripts.",
          "Use textContent, or sanitize the HTML first."),
    _rule("security", "medium", {"javascript"}, r"\bdocument\.write\s*\(",
          "Use of document.write()",
          "document.write() can inject unsafe markup and blocks page rendering.",
          "Create elements with the DOM API instead."),

    # -------------------------------- BUGS --------------------------------
    _rule("bug", "high", None, r"[\w)\]]\s*(?://|/|%)\s*0(?![.\w/])",
          "Division by zero",
          "The code divides (or takes a remainder) by the literal 0, which crashes or gives wrong results.",
          "Check the divisor before dividing."),
    _rule("bug", "medium", {"java"}, r"(?:==|!=)\s*\"|\"\s*(?:==|!=)",
          "Strings compared with ==",
          "In Java, == compares object references, not text, so equal strings can compare as different.",
          "Use \"literal\".equals(value)."),
    _rule("bug", "medium", {"c", "java", "javascript"}, r"\b(?:if|while)\s*\(\s*[A-Za-z_]\w*\s*=\s*[^=\s]",
          "Assignment inside a condition",
          "A single = assigns a value. You probably meant == to compare.",
          "Use == (or ===). If the assignment is intentional, add extra parentheses and a comment."),
    _rule("bug", "medium", {"java", "javascript"}, r"\bcatch\s*\([^)]*\)\s*\{\s*\}",
          "Empty catch block",
          "Errors are silently swallowed, which hides real problems.",
          "Log the error or handle it explicitly."),

    # ------------------------------ PERFORMANCE ---------------------------
    _rule("performance", "medium", {"javascript"}, r"\.innerHTML\s*\+=",
          "innerHTML += inside code",
          "Appending to innerHTML re-parses the entire element each time and is slow.",
          "Build the string first, or use appendChild / insertAdjacentHTML."),
    _rule("performance", "medium", {"c"}, r"\bfor\s*\([^;)]*;[^;)]*\bstrlen\s*\(",
          "strlen() in a loop condition",
          "strlen() walks the whole string on every iteration, which turns a loop into O(n²).",
          "Compute the length once before the loop."),

    # -------------------------------- QUALITY -----------------------------
    _rule("quality", "low", {"javascript"}, r"(?<![=!<>])==(?!=)(?!\s*null\b)",
          "Loose equality (==)",
          "== converts types before comparing, which produces surprising results such as 0 == '' being true.",
          "Use === and !==."),
    _rule("quality", "low", {"javascript"}, r"\bvar\s+\w+",
          "Use of var",
          "var is function-scoped and hoisted, which causes subtle bugs.",
          "Use let or const."),
    _rule("quality", "low", {"javascript"}, r"\bconsole\.log\s*\(",
          "Leftover console.log",
          "Debug output left in code clutters the console and can leak data.",
          "Remove it or use a proper logger."),
    _rule("quality", "low", {"python"}, r"^\s*from\s+\S+\s+import\s+\*",
          "Wildcard import",
          "import * hides where names come from and can overwrite existing names.",
          "Import only the names you need."),
    _rule("quality", "low", {"java"}, r"\.printStackTrace\s*\(",
          "printStackTrace() used for error handling",
          "Stack traces printed to the console are lost in production.",
          "Use a logging framework."),
]


# ===========================================================================
# 2. HELPERS: cleaning code and reading lines
# ===========================================================================
def _strip_line_comment(line, language):
    """Cut a trailing comment, ignoring comment markers inside strings."""
    marker = "#" if language == "python" else "//"
    in_quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if in_quote:
            if ch == "\\":
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
        elif ch in "\"'`":
            in_quote = ch
        elif line.startswith(marker, i):
            return line[:i]
        i += 1
    return line


def _clean_lines(code, language):
    """Blank out comments but keep every line number unchanged."""
    if language != "python":
        code = re.sub(
            r"/\*.*?\*/",
            lambda m: re.sub(r"[^\n]", " ", m.group()),
            code,
            flags=re.S,
        )
    return [_strip_line_comment(line, language) for line in code.split("\n")]


def _next_nonblank(lines, index):
    for line in lines[index:]:
        if line.strip():
            return line.strip()
    return ""


def _dedupe(issues):
    seen, unique = set(), []
    for issue in issues:
        key = (issue["type"], issue["line"], issue["title"].lower())
        if key not in seen:
            seen.add(key)
            unique.append(issue)
    return unique


# ===========================================================================
# 3. PYTHON ANALYSIS (AST)
# ===========================================================================
def _python_checks(code):
    issues = []

    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError) as exc:
        line = getattr(exc, "lineno", None)
        message = getattr(exc, "msg", str(exc))
        issues.append(_issue(
            "syntax", "critical", line, "Syntax error", f"{message}.",
            "Fix this line. Check for a missing colon, bracket, quote, or wrong indentation."))
        return issues

    imported, used = {}, set()

    for node in ast.walk(tree):
        # ---- collect imports and used names ----
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported[(alias.asname or alias.name).split(".")[0]] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            if node.module != "__future__":
                for alias in node.names:
                    if alias.name != "*":
                        imported[alias.asname or alias.name] = node.lineno
        elif isinstance(node, ast.Name):
            used.add(node.id)

        # ---- exception handling ----
        elif isinstance(node, ast.ExceptHandler):
            if node.type is None:
                issues.append(_issue(
                    "bug", "medium", node.lineno, "Bare except",
                    "A bare 'except:' also catches KeyboardInterrupt and SystemExit, hiding real problems.",
                    "Catch specific exceptions, or at least 'except Exception:'."))
            if all(isinstance(stmt, ast.Pass) for stmt in node.body):
                issues.append(_issue(
                    "bug", "medium", node.lineno, "Exception silently ignored",
                    "The except block does nothing, so failures disappear without a trace.",
                    "Log the error or handle it."))

        # ---- function definitions ----
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defaults = list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]
            if any(isinstance(d, (ast.List, ast.Dict, ast.Set)) for d in defaults):
                issues.append(_issue(
                    "bug", "medium", node.lineno, "Mutable default argument",
                    f"Function '{node.name}' uses a list/dict/set as a default. It is created once and shared by every call.",
                    "Use None as the default and create the list inside the function."))
            length = (node.end_lineno or node.lineno) - node.lineno + 1
            if length > 50:
                issues.append(_issue(
                    "quality", "low", node.lineno, "Long function",
                    f"Function '{node.name}' is {length} lines long, which is hard to read and test.",
                    "Split it into smaller functions."))
            if len(node.args.args) > 6:
                issues.append(_issue(
                    "quality", "low", node.lineno, "Too many parameters",
                    f"Function '{node.name}' takes {len(node.args.args)} parameters.",
                    "Group related values into a dataclass or dictionary."))

        # ---- comparisons ----
        elif isinstance(node, ast.Compare):
            for op, comp in zip(node.ops, node.comparators):
                if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(comp, ast.Constant) and comp.value is None:
                    issues.append(_issue(
                        "quality", "low", node.lineno, "Comparison to None with ==",
                        "None should be compared by identity.",
                        "Use 'is None' or 'is not None'."))
                if (isinstance(op, (ast.Is, ast.IsNot)) and isinstance(comp, ast.Constant)
                        and isinstance(comp.value, (str, int, float)) and not isinstance(comp.value, bool)):
                    issues.append(_issue(
                        "bug", "medium", node.lineno, "'is' used with a literal",
                        "'is' checks identity, not equality, so the result can be wrong for numbers and strings.",
                        "Use == or !=."))

        # ---- infinite loops ----
        elif isinstance(node, ast.While):
            if isinstance(node.test, ast.Constant) and node.test.value is True:
                can_exit = any(isinstance(n, (ast.Break, ast.Return, ast.Raise)) for n in ast.walk(node))
                if not can_exit:
                    issues.append(_issue(
                        "bug", "high", node.lineno, "Infinite loop",
                        "'while True' has no break, return, or raise, so it never ends.",
                        "Add an exit condition."))

    # ---- unused imports ----
    for name, line in imported.items():
        if name not in used:
            issues.append(_issue(
                "quality", "low", line, f"Unused import '{name}'",
                "This module is imported but never used.", "Remove the import."))

    # ---- unreachable code ----
    for node in ast.walk(tree):
        for field in ("body", "orelse", "finalbody"):
            stmts = getattr(node, field, None)
            if isinstance(stmts, list):
                for i, stmt in enumerate(stmts[:-1]):
                    if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                        issues.append(_issue(
                            "bug", "low", stmts[i + 1].lineno, "Unreachable code",
                            "This code comes after a return/raise/break/continue, so it never runs.",
                            "Remove it or move it before the jump."))
                        break

    _python_loop_checks(tree, issues)
    return issues


def _python_loop_checks(tree, issues):
    """Nested loops, string building in loops, range(len(...))."""
    def visit(node, depth):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.For, ast.AsyncFor, ast.While)):
                new_depth = depth + 1
                if new_depth == 2:
                    issues.append(_issue(
                        "performance", "medium", child.lineno, "Nested loop (O(n\u00b2))",
                        "A loop inside a loop makes run time grow with the square of the input size.",
                        "Use a dictionary or set for lookups, or restructure the algorithm."))
                elif new_depth >= 3:
                    issues.append(_issue(
                        "performance", "high", child.lineno, f"{new_depth}-level nested loop",
                        "Deeply nested loops grow extremely fast (O(n\u00b3) or worse).",
                        "Reduce nesting with helper functions, precomputed lookups, or a better algorithm."))
                if isinstance(child, ast.For) and isinstance(child.iter, ast.Call) \
                        and getattr(child.iter.func, "id", None) == "range" \
                        and any(isinstance(a, ast.Call) and getattr(a.func, "id", None) == "len"
                                for a in child.iter.args):
                    issues.append(_issue(
                        "quality", "low", child.lineno, "range(len(...)) loop",
                        "Looping by index is harder to read and easier to get wrong.",
                        "Use 'for item in items' or enumerate(items)."))
                visit(child, new_depth)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                visit(child, 0)
            else:
                if (depth > 0 and isinstance(child, ast.AugAssign) and isinstance(child.op, ast.Add)
                        and (isinstance(child.value, ast.JoinedStr)
                             or (isinstance(child.value, ast.Constant) and isinstance(child.value.value, str)))):
                    issues.append(_issue(
                        "performance", "low", child.lineno, "String concatenation in a loop",
                        "Strings are immutable, so each += copies the whole string.",
                        "Collect the parts in a list and use ''.join(parts)."))
                visit(child, depth)

    visit(tree, 0)


# ===========================================================================
# 4. JAVA / C / JAVASCRIPT ANALYSIS
# ===========================================================================
PAIRS = {")": "(", "]": "[", "}": "{"}


def _bracket_check(lines):
    """Report the first unmatched bracket (a common syntax error)."""
    stack = []
    for no, line in enumerate(lines, 1):
        in_quote = None
        i = 0
        while i < len(line):
            ch = line[i]
            if in_quote:
                if ch == "\\":
                    i += 2
                    continue
                if ch == in_quote:
                    in_quote = None
            elif ch in "\"'`":
                in_quote = ch
            elif ch in "([{":
                stack.append((ch, no))
            elif ch in ")]}":
                if not stack or stack[-1][0] != PAIRS[ch]:
                    return [_issue(
                        "syntax", "critical", no, f"Unmatched '{ch}'",
                        f"This closing '{ch}' has no matching opening bracket.",
                        "Check that every (, [ and { has a matching closer.")]
                stack.pop()
            i += 1
    if stack:
        ch, no = stack[-1]
        return [_issue(
            "syntax", "critical", no, f"Unclosed '{ch}'",
            f"This '{ch}' is never closed.", "Add the missing closing bracket.")]
    return []


LOOP_RE = re.compile(r"\b(?:for|while)\s*\(")
CONCAT_RE = re.compile(r"\+=\s*[\"'`]|\b(\w+)\s*=\s*\1\s*\+\s*[\"'`]")


def _brace_loop_checks(lines, language):
    """Track loop nesting using braces; flag nested loops and string building."""
    issues = []
    depth = 0
    stack = []  # entries: [brace depth before the loop, body_opened]

    for no, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped:
            continue

        is_loop = bool(LOOP_RE.search(stripped)) and not re.match(r"\}\s*while\b", stripped)
        if is_loop:
            has_brace = "{" in stripped
            if has_brace or _next_nonblank(lines, no).startswith("{"):
                stack.append([depth, has_brace])
                level = len(stack)
                if level == 2:
                    issues.append(_issue(
                        "performance", "medium", no, "Nested loop (O(n\u00b2))",
                        "A loop inside a loop makes run time grow with the square of the input size.",
                        "Use a hash map / set for lookups, or restructure the algorithm."))
                elif level >= 3:
                    issues.append(_issue(
                        "performance", "high", no, f"{level}-level nested loop",
                        "Deeply nested loops grow extremely fast (O(n\u00b3) or worse).",
                        "Reduce nesting with helper functions or a better algorithm."))

        if stack and language in ("java", "javascript") and CONCAT_RE.search(stripped):
            issues.append(_issue(
                "performance", "low", no, "String concatenation in a loop",
                "Building a string with += inside a loop copies it repeatedly.",
                "Use StringBuilder in Java, or an array with join() in JavaScript."))

        depth += stripped.count("{") - stripped.count("}")
        for entry in stack:
            if not entry[1] and depth > entry[0]:
                entry[1] = True
        while stack and stack[-1][1] and depth <= stack[-1][0]:
            stack.pop()

    return issues


def _c_memory_check(lines):
    allocs = [n for n, l in enumerate(lines, 1) if re.search(r"\b(?:malloc|calloc)\s*\(", l)]
    frees = sum(1 for l in lines if re.search(r"\bfree\s*\(", l))
    if allocs and frees < len(allocs):
        return [_issue(
            "bug", "high" if frees == 0 else "medium", allocs[0], "Possible memory leak",
            f"Memory is allocated {len(allocs)} time(s) but free() appears {frees} time(s).",
            "Call free() on every pointer from malloc()/calloc() when finished, then set it to NULL.")]
    return []


# ===========================================================================
# 5. RUNNING THE RULES
# ===========================================================================
def _regex_checks(lines, language):
    issues = []
    for rule in RULES:
        if rule["languages"] and language not in rule["languages"]:
            continue
        for no, line in enumerate(lines, 1):
            if rule["regex"].search(line):
                issues.append(_issue(
                    rule["kind"], rule["severity"], no,
                    rule["title"], rule["description"], rule["suggestion"]))
    return issues


def _quality_checks(raw_lines):
    issues = []
    long_lines = [n for n, l in enumerate(raw_lines, 1) if len(l) > 120]
    if long_lines:
        issues.append(_issue(
            "quality", "low", long_lines[0], "Very long lines",
            f"{len(long_lines)} line(s) are longer than 120 characters, which is hard to read.",
            "Split long expressions across several lines."))
    todos = [n for n, l in enumerate(raw_lines, 1) if re.search(r"\b(?:TODO|FIXME|HACK)\b", l)]
    if todos:
        issues.append(_issue(
            "quality", "low", todos[0], "Unfinished work markers",
            f"Found {len(todos)} TODO/FIXME/HACK comment(s).",
            "Finish or track these items before release."))
    return issues


def run_static_analysis(code, language):
    raw_lines = code.split("\n")
    clean = _clean_lines(code, language)
    issues = []

    if language == "python":
        issues += _python_checks(code)
    else:
        issues += _bracket_check(clean)
        issues += _brace_loop_checks(clean, language)
        if language == "c":
            issues += _c_memory_check(clean)

    issues += _regex_checks(clean, language)
    issues += _quality_checks(raw_lines)
    return _dedupe(issues)


# ===========================================================================
# 6. AUTOMATIC FIXES (used when no AI key is set)
# ===========================================================================
def apply_auto_fixes(code, language):
    """Apply safe, mechanical fixes. Returns (fixed_code, list_of_descriptions)."""
    fixed = code
    applied = []

    def sub(pattern, replacement, label, flags=0):
        nonlocal fixed
        new_code, count = re.subn(pattern, replacement, fixed, flags=flags)
        if count:
            fixed = new_code
            applied.append(f"{label} ({count}x)")

    if language == "python":
        sub(r"\s*==\s*None\b", " is None", "Replaced '== None' with 'is None'")
        sub(r"\s*!=\s*None\b", " is not None", "Replaced '!= None' with 'is not None'")
        sub(r"^(\s*)except\s*:", r"\1except Exception:", "Changed bare 'except:' to 'except Exception:'", re.M)
        sub(r"verify\s*=\s*False", "verify=True", "Enabled TLS verification")
        sub(r"(\.run\([^)]*?)debug\s*=\s*True", r"\1debug=False", "Turned off Flask debug mode")
        sub(r"\bhashlib\.(?:md5|sha1)\(", "hashlib.sha256(", "Replaced weak hash with SHA-256")

    elif language == "javascript":
        sub(r"\bvar\b(?=\s+\w)", "let", "Replaced 'var' with 'let'")
        sub(r"(?<![=!<>])==(?!=)(?!\s*null\b)", "===", "Replaced '==' with '==='")
        sub(r"(?<![=!])!=(?!=)(?!\s*null\b)", "!==", "Replaced '!=' with '!=='")
        sub(r"\.innerHTML\s*=(?!=)", ".textContent =", "Replaced innerHTML with textContent (XSS safe)")

    elif language == "java":
        sub(r"(\b[\w.]+)\s*==\s*(\"(?:[^\"\\\n]|\\.)*\")", r"\2.equals(\1)", "Used .equals() for string comparison")
        sub(r"(\b[\w.]+)\s*!=\s*(\"(?:[^\"\\\n]|\\.)*\")", r"!\2.equals(\1)", "Used !.equals() for string comparison")
        sub(r"getInstance\(\s*\"(?:MD5|SHA-?1)\"\s*\)", 'getInstance("SHA-256")', "Replaced weak hash with SHA-256", re.I)

    elif language == "c":
        sub(r"\bgets\s*\(\s*(\w+)\s*\)", r"fgets(\1, sizeof(\1), stdin)", "Replaced gets() with fgets()")
        sub(r"\bstrcpy\s*\(\s*(\w+)\s*,\s*([^;]+?)\)\s*;", r'snprintf(\1, sizeof(\1), "%s", \2);',
            "Replaced strcpy() with snprintf() (assumes a char array)")
        sub(r"\bsprintf\s*\(\s*(\w+)\s*,", r"snprintf(\1, sizeof(\1),", "Replaced sprintf() with snprintf()")
        sub(r"\bprintf\s*\(\s*([A-Za-z_]\w*)\s*\)", r'printf("%s", \1)', "Fixed printf format string")

    return fixed, applied


# ===========================================================================
# 7. OPTIONAL CLAUDE LAYER
# ===========================================================================
LLM_SYSTEM = (
    "You are a senior software engineer doing a code review. "
    "Reply with one JSON object and nothing else: no markdown, no commentary."
)


def _build_prompt(code, language, static_issues):
    known = "\n".join(f"- line {i['line']}: {i['title']}" for i in static_issues[:25]) or "- none"
    return f"""Review the following {language} code.

Already found by static analysis (do not repeat these, but DO fix them in improved_code):
{known}

Look for additional problems: logic bugs, unhandled edge cases, security vulnerabilities,
performance problems, and quality issues.

Return JSON with exactly this shape:
{{
  "issues": [
    {{"type": "bug|security|performance|quality|syntax",
      "severity": "low|medium|high|critical",
      "line": 12,
      "title": "short title",
      "description": "what is wrong and why it matters",
      "suggestion": "how to fix it"}}
  ],
  "improved_code": "the complete corrected program",
  "summary": "two sentences describing the overall quality"
}}

Rules: "line" is an integer or null. Keep the same language and the same behavior.
"improved_code" must be complete and runnable.

CODE:
{code}"""


def _parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object found in the AI response")
    return json.loads(text[start:end + 1])


def _llm_review(code, language, static_issues, api_key, model):
    import anthropic  # imported here so the app still runs if the package is missing

    client = anthropic.Anthropic(api_key=api_key, timeout=90.0)
    message = client.messages.create(
        model=model,
        max_tokens=8000,
        system=LLM_SYSTEM,
        messages=[{"role": "user", "content": _build_prompt(code, language, static_issues)}],
    )
    text = "".join(block.text for block in message.content if block.type == "text")
    return _parse_json(text)


def _normalize_llm_issues(raw_issues):
    """Never trust AI output: force every field into a safe, known shape."""
    cleaned = []
    for item in raw_issues or []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type", "quality")).lower()
        severity = str(item.get("severity", "low")).lower()
        if kind not in VALID_TYPES:
            kind = "quality"
        if severity not in SEVERITY_WEIGHT:
            severity = "low"
        line = item.get("line")
        line = line if isinstance(line, int) and line > 0 else None
        cleaned.append(_issue(
            kind, severity, line,
            str(item.get("title", "Issue"))[:120],
            str(item.get("description", ""))[:600],
            str(item.get("suggestion", ""))[:600],
            source="ai"))
    return cleaned


# ===========================================================================
# 8. SCORING AND THE PUBLIC FUNCTION
# ===========================================================================
def compute_scores(issues):
    def penalty(kinds):
        return sum(SEVERITY_WEIGHT[i["severity"]] for i in issues if i["type"] in kinds)

    return {
        "overall": max(0, 100 - penalty(VALID_TYPES)),
        "security": max(0, 100 - penalty({"security"})),
        "performance": max(0, 100 - penalty({"performance"})),
        "maintainability": max(0, 100 - penalty({"quality", "bug", "syntax"})),
    }


def security_risk_level(issues):
    levels = [i["severity"] for i in issues if i["type"] == "security"]
    if not levels:
        return "None"
    return max(levels, key=SEVERITY_ORDER.index).capitalize()


def _default_summary(issues, scores):
    if not issues:
        return "The automated checks found no problems. Nice work."
    serious = sum(1 for i in issues if i["severity"] in ("critical", "high"))
    plural = "s" if len(issues) != 1 else ""
    return (f"Found {len(issues)} issue{plural}, {serious} of them high or critical. "
            f"Overall quality score: {scores['overall']}/100.")


def analyze_code(code, language, api_key="", model=""):
    language = language.lower()
    code = code.replace("\r\n", "\n").replace("\r", "\n")

    issues = run_static_analysis(code, language)
    improved_code, applied_fixes = apply_auto_fixes(code, language)
    summary, mode, ai_error = "", "rules", None

    if api_key:
        try:
            ai = _llm_review(code, language, issues, api_key, model)
            issues = _dedupe(issues + _normalize_llm_issues(ai.get("issues")))
            candidate = ai.get("improved_code")
            if isinstance(candidate, str) and candidate.strip():
                improved_code = candidate.strip("\n")
                applied_fixes = ["Code rewritten by the AI reviewer"]
            summary = str(ai.get("summary", ""))[:500]
            mode = "rules+ai"
        except Exception as exc:  # network, key, quota, bad JSON ...
            logger.warning("AI review failed: %s", exc)
            ai_error = "The AI review was unavailable, so only rule-based results are shown."

    issues.sort(key=lambda i: (-SEVERITY_ORDER.index(i["severity"]), i["line"] or 10 ** 9))
    scores = compute_scores(issues)

    by_severity = {s: 0 for s in reversed(SEVERITY_ORDER)}
    by_type = {t: 0 for t in sorted(VALID_TYPES)}
    for issue in issues:
        by_severity[issue["severity"]] += 1
        by_type[issue["type"]] += 1

    performance_tips = []
    for issue in issues:
        if issue["type"] == "performance" and issue["suggestion"] not in performance_tips:
            performance_tips.append(issue["suggestion"])

    return {
        "language": language,
        "mode": mode,
        "ai_error": ai_error,
        "summary": summary or _default_summary(issues, scores),
        "issues": issues,
        "scores": scores,
        "security_risk": security_risk_level(issues),
        "counts": {"total": len(issues), "by_severity": by_severity, "by_type": by_type},
        "performance_suggestions": performance_tips,
        "applied_fixes": applied_fixes,
        "improved_code": improved_code,
        "changed": improved_code.strip() != code.strip(),
    }