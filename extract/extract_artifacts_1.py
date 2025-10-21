import json, pathlib, itertools, re, sys
from tqdm import tqdm
from php_parser import parser as php_parser  # wrapper around tree_sitter PHP
from ruamel.yaml import YAML

ROOT = pathlib.Path('~/drupal-src').expanduser()
INDEX = ROOT / 'drupal_file_index.jsonl'
OUT_ARTIFACTS = ROOT / 'artifacts.jsonl'
yaml = YAML(typ='safe')

def read_index():
    with open(INDEX) as f:
        for line in f:
            yield json.loads(line)

def clean_docblock(doc):
    """Strip * and leading spaces from a PHPDoc block."""
    if not doc:
        return ""
    lines = doc.strip().splitlines()
    cleaned = []
    for line in lines:
        line = re.sub(r'^\s*\* ?', '', line)  # remove leading "* "
        cleaned.append(line)
    return "\n".join(cleaned).strip()

def extract_php(file_path: pathlib.Path):
    """Yield a dict per function/method/hook/class."""
    src = file_path.read_text(encoding='utf-8')
    tree = php_parser.parse(bytes(src, 'utf8'))
    root_node = tree.root_node

    # Helper to get source slice
    def src_slice(node):
        return src[node.start_byte:node.end_byte]

    # Walk the tree for function / method definitions
    for node in root_node.children:
        # Simple recursion – you can also use tree_sitter's query language for speed.
        stack = [node]
        while stack:
            cur = stack.pop()
            if cur.type in ('function_definition', 'method_declaration'):
                # name
                name_node = cur.child_by_field_name('name')
                name = src_slice(name_node).strip()
                # parameters
                params_node = cur.child_by_field_name('parameters')
                params = src_slice(params_node).strip()
                # docblock (optional)
                doc_node = cur.prev_named_sibling
                doc = None
                if doc_node and doc_node.type == 'comment':
                    doc = clean_docblock(src_slice(doc_node))
                # body
                body_node = cur.child_by_field_name('body')
                body = src_slice(body_node).strip()
                # Full signature (including visibility for methods)
                signature = src_slice(cur).split('{')[0].strip()
                # Yield a structured artifact
                yield {
                    "file": str(file_path.relative_to(ROOT)),
                    "type": cur.type,
                    "name": name,
                    "signature": signature,
                    "docblock": doc,
                    "params": params,
                    "body": body,
                    "full_source": src_slice(cur).strip()
                }
            # Recurse
            for child in cur.children:
                stack.append(child)

def extract_yaml(file_path: pathlib.Path):
    """Return a dict of top‑level keys (useful for hook settings)."""
    try:
        data = yaml.load(file_path.read_text())
        if isinstance(data, dict):
            return {"file": str(file_path.relative_to(ROOT)),
                    "type": "yaml",
                    "keys": list(data.keys()),
                    "content": data}
    except Exception:
        return None

def main():
    out = open(OUT_ARTIFACTS, 'w')
    for entry in tqdm(read_index(), desc="Processing files"):
        path = ROOT / entry['path']
        if entry['suffix'] == '.php':
            for art in extract_php(path):
                out.write(json.dumps(art) + "\n")
        elif entry['suffix'] in ('.yml', '.yaml'):
            yaml_art = extract_yaml(path)
            if yaml_art:
                out.write(json.dumps(yaml_art) + "\n")
        # Add more extractors (twig, js) as needed
    out.close()
    print("Artifacts written to", OUT_ARTIFACTS)

if __name__ == '__main__':
    main()
