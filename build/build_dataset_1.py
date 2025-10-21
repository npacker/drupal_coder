import json, pathlib, random, hashlib, itertools, sys
from tqdm import tqdm

ROOT = pathlib.Path('~/drupal-src').expanduser()
ARTIFACTS = ROOT / 'artifacts.jsonl'
OUT_TRAIN = ROOT / 'drupal_dataset_train.jsonl'
OUT_VAL   = ROOT / 'drupal_dataset_val.jsonl'

MAX_PROMPT_TOKENS = 400   # keep within 2k context (Mistral‑Small is 32k)
MAX_COMPLETION_TOKENS = 1024

def hash_prompt(prompt):
    return hashlib.sha256(prompt.encode('utf-8')).hexdigest()

def truncate_by_tokens(text, tokenizer, max_tokens):
    """Very cheap token‑count – just split on whitespace; replace with tiktoken if needed."""
    tokens = text.split()
    if len(tokens) <= max_tokens:
        return text
    return " ".join(tokens[:max_tokens]) + " ..."

def make_pairs(artifact):
    """Yield several (prompt, completion) pairs from a single artifact."""
    # Load a tokenizer for accurate token counting (Mistral uses the Llama‑3 tokenizer)
    # We'll lazily import it only once.
    global tokenizer
    if tokenizer is None:
        import tiktoken
        tokenizer = tiktoken.get_encoding('cl100k_base')  # works for Mistral/LLama‑3

    # Helper to count tokens
    def n_tokens(txt):
        return len(tokenizer.encode(txt))

    # 1️⃣ Docblock → full source (if docblock exists)
    if artifact.get('docblock'):
        prompt = f"Implement the function described by the following PHPDoc:\n\n{artifact['docblock']}"
        completion = artifact['full_source']
        if n_tokens(prompt) <= MAX_PROMPT_TOKENS and n_tokens(completion) <= MAX_COMPLETION_TOKENS:
            yield prompt, completion

    # 2️⃣ Signature → body
    prompt = f"Complete the implementation of the function with this signature:\n\n{artifact['signature']}"
    completion = artifact['body']
    if n_tokens(prompt) <= MAX_PROMPT_TOKENS and n_tokens(completion) <= MAX_COMPLETION_TOKENS:
        yield prompt, completion

    # 3️⃣ Incomplete → completed (first 5 lines -> rest)
    src_lines = artifact['full_source'].splitlines()
    if len(src_lines) > 8:  # keep at least 3 lines for completion
        prompt_src = "\n".join(src_lines[:5])
        completion_src = "\n".join(src_lines[5:])
        if n_tokens(prompt_src) <= MAX_PROMPT_TOKENS and n_tokens(completion_src) <= MAX_COMPLETION_TOKENS:
            yield f"Complete the following code snippet:\n\n{prompt_src}", completion_src

    # 4️⃣ Hook‑specific (detect common Drupal hooks)
    if artifact['type'] in ('function_definition', 'method_declaration') and artifact['name'].startswith('hook_'):
        hook_name = artifact['name']
        prompt = f"Write a Drupal hook implementation for `{hook_name}`."
        completion = artifact['full_source']
        if n_tokens(prompt) <= MAX_PROMPT_TOKENS and n_tokens(completion) <= MAX_COMPLETION_TOKENS:
            yield prompt, completion

    # 5️⃣ YAML key → description (only for yaml artifacts)
    if artifact['type'] == 'yaml' and artifact.get('keys'):
        # We'll generate a simple description using the key name; real description can be
        # later enriched by the synthetic LLM step.
        for key in artifact['keys']:
            prompt = f"What does the `{key}` key mean in a Drupal *.yml file?"
            # placeholder – will be replaced by synthetic generation later.
            completion = "(description placeholder – to be filled by synthetic LLM)"
            yield prompt, completion

tokenizer = None

def main():
    seen_hashes = set()
    train_f = open(OUT_TRAIN, 'w')
    val_f   = open(OUT_VAL, 'w')
    total = 0
    for line in tqdm(open(ARTIFACTS), desc="Building pairs"):
        art = json.loads(line)
        for prompt, completion in make_pairs(art):
            # Deduplication on prompt hash
            ph = hash_prompt(prompt)
            if ph in seen_hashes:
                continue
            seen_hashes.add(ph)
            # Convert to chat schema
            record = {
                "messages": [
                    {"role": "user",   "content": prompt},
                    {"role": "assistant", "content": completion}
                ]
            }
            # Random split
            out_f = train_f if random.random() < 0.95 else val_f
            out_f.write(json.dumps(record) + "\n")
            total += 1
    train_f.close()
    val_f.close()
    print(f"✅ Finished – {total:,} examples written (train/val split 95/5)")

if __name__ == '__main__':
    main()
