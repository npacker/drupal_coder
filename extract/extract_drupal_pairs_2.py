import json, re, hashlib
from pathlib import Path
from tqdm.auto import tqdm
from tree_sitter import Language, Parser
import subprocess
import sys

# ------------------------------------------------------------------
# 1️⃣ Load the PHP grammar compiled above
# ------------------------------------------------------------------
PHP_LANG = Language('build/php_lang.so', 'php')
parser = Parser()
parser.set_language(PHP_LANG)

# ------------------------------------------------------------------
# 2️⃣ Helpers
# ------------------------------------------------------------------
def read_file(fp: Path) -> str:
    return fp.read_text(encoding='utf-8', errors='ignore')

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

# ------------------------------------------------------------------
# 3️⃣ Prompt / Completion generation strategies
# ------------------------------------------------------------------
def make_prompt_from_doc(doc: str, name: str, kind: str) -> str:
    """
    Turn a docblock into a natural‑language request.
    Example:
        /** Implements hook_form_alter().
         *  Adds a CSS class to every form.
         */
    => "Write a Drupal hook implementation for hook_form_alter that adds a CSS class to every form."
    """
    # Strip comment markers
    doc_clean = re.sub(r'^\s*\*+ ?', '', doc, flags=re.MULTILINE).strip()
    # Very simple heuristic: first line often contains the intent
    first_line = doc_clean.splitlines()[0] if doc_clean else ''
    # Fallback to generic template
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
# 4️⃣ Walk a file, collect snippets
# ------------------------------------------------------------------
def extract_from_php(file_path: Path):
    source_bytes = read_file(file_path).encode('utf8')
    tree = parser.parse(source_bytes)
    root = tree.root_node

    # Gather preceding comment nodes (docblocks)
    comments = {}
    for comment_node in root.children:
        if comment_node.type == 'comment':
            # Look ahead to see if the next sibling is a function/class/etc.
            nxt = comment_node.next_named_sibling
            if nxt and nxt.type in ('function_definition', 'class_declaration', 'method_declaration'):
                comments[nxt.id] = comment_node

    pairs = []
    def recurse(node):
        # Functions (including methods)
        if node.type in ('function_definition', 'method_declaration'):
            name_node = node.child_by_field_name('name')
            name = source_bytes[name_node.start_byte:name_node.end_byte].decode('utf8')
            kind = 'function' if node.type == 'function_definition' else 'method'
            doc_node = comments.get(node.id)
            doc = source_bytes[doc_node.start_byte:doc_node.end_byte].decode('utf8') if doc_node else ''
            prompt = make_prompt_from_doc(doc, name, kind) if doc else f"Write a PHP {kind} named {name}."
            completion = make_completion_from_node(source_bytes, node)
            pairs.append((prompt, completion))

        # Classes (including abstract/interface)
        if node.type == 'class_declaration':
            name_node = node.child_by_field_name('name')
            name = source_bytes[name_node.start_byte:name_node.end_byte].decode('utf8')
            doc_node = comments.get(node.id)
            doc = source_bytes[doc_node.start_byte:doc_node.end_byte].decode('utf8') if doc_node else ''
            prompt = make_prompt_from_doc(doc, name, 'class')
            completion = make_completion_from_node(source_bytes, node)
            pairs.append((prompt, completion))

        # Drupal hook implementations – heuristics based on naming convention
        if node.type == 'function_definition':
            name_node = node.child_by_field_name('name')
            fn_name = source_bytes[name_node.start_byte:name_node.end_byte].decode('utf8')
            if fn_name.startswith('hook_'):
                # Use the same prompt style as doc‑block if present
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
# 5️⃣ Main driver – walk the whole repo
# ------------------------------------------------------------------
def main(repo_root: str, out_path: str):
    repo = Path(repo_root)
    out_file = Path(out_path)
    seen_hashes = set()
    with out_file.open('w', encoding='utf-8') as fout:
        for php_file in tqdm(list(repo.rglob('*.php')), desc="Scanning PHP files"):
            try:
                pairs = extract_from_php(php_file)
            except Exception as e:
                print(f"[WARN] Failed parsing {php_file}: {e}", file=sys.stderr)
                continue

            for prompt, completion in pairs:
                # Basic sanity filters
                if len(prompt) < 10 or len(completion) < 20:
                    continue
                # Optional lint check – keep only syntactically valid code
                if not php_lint(completion):
                    continue
                # Dedup
                h = hash_pair(prompt, completion)
                if h in seen_hashes:
                    continue
                seen_hashes.add(h)

                record = {"prompt": prompt, "completion": completion}
                fout.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"✅  Finished – {out_file} contains {len(seen_hashes)} unique pairs")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default=r"C:\data\drupal", help="Root of the Drupal checkout")
    parser.add_argument("--out", default=r"C:\data\drupal_raw.jsonl")
    args = parser.parse_args()
    main(args.repo, args.out)
