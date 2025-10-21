import os, json, re, hashlib
from pathlib import Path
from tqdm import tqdm
from tree_sitter import Parser
from utils.tree_sitter_php import parser, PHP_LANGUAGE
from datasets import Dataset, DatasetDict

# ----------------------------------------------------------------------
# Configurable constants
# ----------------------------------------------------------------------
ROOT = Path(os.getenv("DRUPAL_ROOT", "~/drupal"))  # set env var if you like
MAX_TOKENS = 1024          # sanity filter for unsloth (4‑bit models)
MIN_CODE_LINES = 3
MAX_CODE_LINES = 200
IGNORE_DIRS = {".git", "node_modules", "vendor", "__pycache__"}
ALLOWED_EXT = {".php", ".module", ".inc", ".install", ".theme", ".twig", ".js", ".ts"}

# ----------------------------------------------------------------------
# Utility functions
# ----------------------------------------------------------------------
def is_source_file(p: Path):
    return p.suffix.lower() in ALLOWED_EXT and not any(part in IGNORE_DIRS for part in p.parts)

def read_file(p: Path):
    try:
        return p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return p.read_text(encoding="latin-1", errors="ignore")

def hash_pair(prompt, completion):
    return hashlib.sha256((prompt + completion).encode()).hexdigest()

def token_estimate(text: str):
    # Rough estimate: 1 token ≈ 4 characters for English code
    return len(text) // 4

# ----------------------------------------------------------------------
# Extraction logic
# ----------------------------------------------------------------------
def extract_from_php(source: str, file_path: str):
    """Yield (prompt, completion) tuples from a single PHP source string."""
    tree = parser.parse(bytes(source, "utf8"))
    root = tree.root_node

    # Walk the tree and collect function & class nodes
    cursor = root.walk()
    reached_root = False
    while not reached_root:
        node = cursor.node

        # 1️⃣ Function / Method docstring → full function
        if node.type in ("function_definition", "method_declaration"):
            # Grab the preceding comment block (if any)
            comment = None
            # Tree‑sitter gives us the start byte; we can look back a few lines
            start_byte = node.start_byte
            before = source[:start_byte]
            # Simple regex to capture the last /** ... */ block before the node
            m = re.search(r"/\*\*[\s\S]*?\*/\s*$", before, re.MULTILINE)
            if m:
                comment = m.group(0).strip()
                # Prompt = comment (strip leading * and spaces)
                prompt = re.sub(r"^\s*\*\s?", "", comment, flags=re.MULTILINE)
                # Completion = the whole function source
                func_src = source[node.start_byte:node.end_byte]
                # Clean up the prompt a bit
                prompt = prompt.replace("\r", "").strip()
                if len(prompt.split()) > 2:  # avoid trivial prompts
                    yield prompt, func_src

        # 2️⃣ Signature → Body (use only the signature line as prompt)
        if node.type in ("function_definition", "method_declaration"):
            # Grab the signature line (up to opening brace)
            sig_end = source.find("{", node.start_byte, node.end_byte)
            if sig_end != -1:
                signature = source[node.start_byte:sig_end].strip()
                body = source[sig_end:].strip()
                # Only keep if body is not empty and not just `{}`.
                if len(body) > 2 and not re.fullmatch(r"\{\s*\}", body):
                    yield signature, body

        # 3️⃣ Partial code → Completion (simple sliding window)
        # We'll do a separate pass after we have the raw file content.

        # Move cursor
        if cursor.goto_first_child():
            continue
        if cursor.goto_next_sibling():
            continue
        while True:
            if not cursor.goto_parent():
                reached_root = True
                break
            if cursor.goto_next_sibling():
                break

def extract_partial_pairs(source: str, file_path: str, min_len=30, max_len=500):
    """Yield (partial, rest) pairs using a sliding window."""
    lines = source.splitlines()
    n = len(lines)
    if n < min_len:
        return
    # Randomly pick a split point (but deterministic for reproducibility)
    for split in range(min_len, min(max_len, n - 1), 50):
        prompt = "\n".join(lines[:split])
        completion = "\n".join(lines[split:])
        # Simple quality filter
        if len(completion.strip()) == 0:
            continue
        if token_estimate(prompt) > MAX_TOKENS or token_estimate(completion) > MAX_TOKENS:
            continue
        yield prompt, completion

def extract_commit_pairs(repo_path: Path):
    """Yield (commit_message, diff) pairs using `git log`."""
    import subprocess, shlex
    cmd = "git -C {} log -p --reverse --no-merges --pretty=format:'%H%n%B%n---END---'".format(
        shlex.quote(str(repo_path))
    )
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True, check=True)
    entries = result.stdout.split("---END---\n")
    for entry in entries:
        lines = entry.strip().splitlines()
        if not lines:
            continue
        commit_hash = lines[0]
        # First non‑empty line after hash is the subject
        subject = ""
        body = []
        for l in lines[1:]:
            if l.strip() == "":
                continue
            if subject == "":
                subject = l.strip()
            else:
                body.append(l.rstrip())
        # Diff starts after an empty line; we can extract everything after a line starting with "diff --git"
        diff_start = None
        for i, l in enumerate(lines):
            if l.startswith("diff --git"):
                diff_start = i
                break
        if diff_start is None:
            continue
        diff = "\n".join(lines[diff_start:])
        prompt = f"{subject}\n\n{'\n'.join(body)}".strip()
        if prompt and diff:
            yield prompt, diff

# ----------------------------------------------------------------------
# Main driver
# ----------------------------------------------------------------------
def main():
    out_path = Path("drupal_pairs.jsonl")
    seen_hashes = set()
    with out_path.open("w", encoding="utf-8") as out_f:
        # Walk the repository
        for file_path in tqdm(list(ROOT.rglob("*")), desc="Scanning files"):
            if not is_source_file(file_path):
                continue
            source = read_file(file_path)
            # 1️⃣ Docstring → Code & Signature → Body
            for prompt, completion in extract_from_php(source, str(file_path)):
                if token_estimate(prompt) > MAX_TOKENS or token_estimate(completion) > MAX_TOKENS:
                    continue
                h = hash_pair(prompt, completion)
                if h in seen_hashes:
                    continue
                seen_hashes.add(h)
                out_f.write(json.dumps({
                    "prompt": prompt,
                    "completion": completion,
                    "metadata": {
                        "file": str(file_path.relative_to(ROOT)),
                        "type": "docstring_to_code"
                    }
                }) + "\n")
            # 2️⃣ Partial → Completion (sliding window)
            for prompt, completion in extract_partial_pairs(source, str(file_path)):
                h = hash_pair(prompt, completion)
                if h in seen_hashes:
                    continue
                seen_hashes.add(h)
                out_f.write(json.dumps({
                    "prompt": prompt,
                    "completion": completion,
                    "metadata": {
                        "file": str(file_path.relative_to(ROOT)),
                        "type": "partial_to_rest"
                    }
                }) + "\n")

        # 3️⃣ Commit‑message → Diff (optional – can be huge)
        repo_path = ROOT / "core"   # change if you want the whole monorepo
        for prompt, completion in tqdm(extract_commit_pairs(repo_path), desc="Commit pairs"):
            h = hash_pair(prompt, completion)
            if h in seen_hashes:
                continue
            seen_hashes.add(h)
            out_f.write(json.dumps({
                "prompt": prompt,
                "completion": completion,
                "metadata": {"type": "commit_to_diff"}
            }) + "\n")

    print(f"✅ Finished – {out_path} contains {len(seen_hashes)} unique pairs")

if __name__ == "__main__":
    main()
