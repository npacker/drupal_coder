import json, pathlib, hashlib, sys, re
from tqdm import tqdm

ROOT = pathlib.Path('~/drupal-src').expanduser()
REAL_TRAIN = ROOT / 'drupal_dataset_train.jsonl'
REAL_VAL   = ROOT / 'drupal_dataset_val.jsonl'
SYNTH     = ROOT / 'synthetic_dataset.jsonl'

MERGED_TRAIN = ROOT / 'merged_train.jsonl'
MERGED_VAL   = ROOT / 'merged_val.jsonl'

MAX_TOKENS = 4096  # total (prompt+completion) – safe for Mistral‑Small

# Use tiktoken for token counting
import tiktoken
enc = tiktoken.get_encoding('cl100k_base')

def token_len(text):
    return len(enc.encode(text))

def hash_pair(pair):
    # Hash only the prompt (dedup on prompt)
    prompt = pair['messages'][0]['content']
    return hashlib.sha256(prompt.encode('utf-8')).hexdigest()

def is_valid_pair(pair):
    # Basic sanity checks
    if len(pair['messages']) != 2:
        return False
    prompt, completion = pair['messages'][0]['content'], pair['messages'][1]['content']
    if not prompt.strip() or not completion.strip():
        return False
    if token_len(prompt) + token_len(completion) > MAX_TOKENS:
        return False
    # Optional: filter out extremely short completions (< 10 tokens)
    if token_len(completion) < 10:
        return False
    # Filter out placeholders from synthetic stage
    if "(description placeholder" in completion:
        return False
    return True

def stream_file(path):
    with open(path, 'r') as f:
        for line in f:
            yield json.loads(line)

def main():
    seen = set()
    train_out = open(MERGED_TRAIN, 'w')
    val_out   = open(MERGED_VAL, 'w')
    # First, ingest real train + synthetic (shuffle a bit)
    all_train = list(stream_file(REAL_TRAIN)) + list(stream_file(SYNTH))
    random.shuffle(all_train)
    # Split 95/5 again (or keep original split)
    for pair in tqdm(all_train, desc="Processing train+synthetic"):
        if not is_valid_pair(pair):
            continue
        h = hash_pair(pair)
        if h in seen:
            continue
        seen.add(h)
        out_f = train_out if random.random() < 0.95 else val_out
        out_f.write(json.dumps(pair) + "\n")
    # Add the original validation set (filtered)
    for pair in tqdm(stream_file(REAL_VAL), desc="Processing real validation"):
        if not is_valid_pair(pair):
            continue
        h = hash_pair(pair)
        if h in seen:
            continue
        seen.add(h)
        val_out.write(json.dumps(pair) + "\n")
    train_out.close()
    val_out.close()
    print(f"✅ Merged dataset ready: {MERGED_TRAIN} & {MERGED_VAL}")
    print(f"Unique examples: {len(seen)}")

if __name__ == '__main__':
    main()
