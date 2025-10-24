import json, pathlib, re, sys, hashlib
from pathlib import Path
from tqdm.auto import tqdm
from utils.tree_sitter_php import PHP_LANG, parser
import subprocess

# ------------------------------------------------------------------
# Configuration
# ------------------------------------------------------------------
ROOT = Path(os.getenv("DRUPAL_ROOT", "~/drupal")).expanduser()
IGNORE_DIRS = {".git", "node_modules", "vendor", "__pycache__"}
ALLOWED_EXT = {".php", ".module", ".inc", ".install", ".theme", ".twig", ".js", ".ts"}
MAX_TOKENS = 1024
MIN_CODE_LINES = 3
MAX_CODE_LINES = 200


# ------------------------------------------------------------------
# Utility functions
# ------------------------------------------------------------------
def read_file(fp: Path) -> str:
    try:
        return fp.read_text(encoding='utf-8')
    except UnicodeDecodeError:
        return fp.read_text(encoding='latin-1', errors='ignore')

def php_lint(code: str) -> bool:
    """Return True if `php -l` says the snippet is syntactically valid."""
    import tempfile, os
    with tempfile.NamedTemporaryFile('w', suffix='.php', delete=False) as tmp:
        tmp.write(code)
        tmp_path = tmp.name
    result = subprocess.run(['php', '-l', tmp_path],
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            text=True)
    os.unlink(tmp_path)
    return result.returncode == 0

def hash_pair(prompt: str, completion: str) -> str:
    return hashlib.sha256((prompt + completion).encode('utf-8')).hexdigest()

def make_prompt_from_doc(doc: str, name: str, kind: str) -> str:
    """
    Turn a docblock into a natural-language request.
    Example:
        /** Implements hook_form_alter().
         *  Adds a CSS class to every form.
         */
    => "Write a Drupal hook implementation for hook_form_alter that adds a CSS class to every form."
    """
    doc_clean = re.sub(r'^\s*\*+ ?', '', doc, flags=re.MULTILINE).strip()
    first_line = doc_clean.splitlines()[0] if doc_clean else ''
    if kind == 'function':
        tmpl = "Write a PHP function named {name} that {desc}."
    elif kind == 'hook':
        tmpl = "Write a Drupal hook implementation for {name} that {desc}."
    else:
        tmpl = "Write a PHP {kind} named {name} that {desc}."
    desc = first_line.rstrip('.')
    return tmpl.format(name=name, desc=desc, kind=kind)

def make_completion_from_node(source: str, node) -> str:
    """Extract the full source of a node (function, class, etc.)."""
    return source[node.start_byte:node.end_byte].decode('utf8')

# ------------------------------------------------------------------
# Main extraction logic
# ------------------------------------------------------------------
def extract_from_php(file_path: Path):
    """Yield (prompt, completion) pairs from a single PHP file."""
    source_bytes = read_file(file_path).encode('utf8')
    tree = parser.parse(source_bytes)
    root = tree.root_node

    # Gather preceding comment nodes (docblocks)
    comments = {}
    for comment_node in root.children:
        if comment_node.type == 'comment':
            nxt = comment_node.next_named_sibling
            if nxt and nxt.type in ('function_definition', 'class_declaration', 'method_declaration'):
                comments[nxt.id] = comment_node

    pairs = []
    def recurse(node):
        # Functions and methods
        if node.type in ('function_definition', 'method_declaration'):
            name_node = node.child_by_field_name('name')
            name = source_bytes[name_node.start_byte:name_node.end_byte].decode('utf8')
            kind = 'function' if node.type == 'function_definition' else 'method'
            doc_node = comments.get(node.id)
            doc = source_bytes[doc_node.start_byte:doc_node.end_byte].decode('utf8') if doc_node else ''
            prompt = make_prompt_from_doc(doc, name, kind) if doc else f"Write a PHP {kind} named {name}."
            completion = make_completion_from_node(source_bytes, node)
            pairs.append((prompt, completion))

        # Classes
        if node.type == 'class_declaration':
            name_node = node.child_by_field_name('name')
            name = source_bytes[name_node.start_byte:name_node.end_byte].decode('utf8')
            doc_node = comments.get(node.id)
            doc = source_bytes[doc_node.start_byte:doc_node.end_byte].decode('utf8') if doc_node else ''
            prompt = make_prompt_from_doc(doc, name, 'class')
            completion = make_completion_from_node(source_bytes, node)
            pairs.append((prompt, completion))

        # Drupal hook implementations
        if node.type == 'function_definition':
            name_node = node.child_by_field_name('name')
            fn_name = source_bytes[name_node.start_byte:name_node.end_byte].decode('utf8')
            if fn_name.startswith('hook_'):
                doc_node = comments.get(node.id)
                doc = source_bytes[doc_node.start_byte:doc_node.end_byte].decode('utf8') if doc_node else ''
                prompt = make_prompt_from_doc(doc, fn_name, 'hook')
                completion = make_completion_from_node(source_bytes, node)
                pairs.append((prompt, completion))

        for child in node.children:
            recurse(child)

    recurse(root)
    return pairs

# ------------------------------------------------------------------
# Main driver
# ------------------------------------------------------------------
def main():
    out_path = ROOT / 'drupal_pairs.jsonl'
    seen_hashes = set()
    with out_path.open('w', encoding='utf-8') as fout:
        for file_path in tqdm(list(ROOT.rglob("*")), desc="Scanning PHP files"):
            if not (file_path.suffix.lower() in ALLOWED_EXT and not any(part in IGNORE_DIRS for part in file_path.parts)):
                continue
            try:
                pairs = extract_from_php(file_path)
            except Exception as e:
                print(f"[WARN] Failed parsing {file_path}: {e}", file=sys.stderr)
                continue

            for prompt, completion in pairs:
                if len(prompt) < 10 or len(completion) < 20:
                    continue
                if not php_lint(completion):
                    continue
                h = hash_pair(prompt, completion)
                if h in seen_hashes:
                    continue
                seen_hashes.add(h)
                record = {"prompt": prompt, "completion": completion}
                fout.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"✅  Finished – {out_path} contains {len(seen_hashes)} unique pairs")

if __name__ == "__main__":
    main()
