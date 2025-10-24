import json, hashlib, random
from pathlib import Path
from tqdm.auto import tqdm
from datasets import Dataset, DatasetDict
from transformers import AutoTokenizer

# ------------------------------------------------------------------
# Configuration
# ------------------------------------------------------------------
MAX_TOKENS = 8192
TOKENIZER_NAME = "mistralai/Mistral-7B-v0.1"
REAL_PATH = Path("drupal_pairs.jsonl")
SYNTH_PATH = Path("synthetic_drupal_pairs.jsonl")
OUT_PATH = Path("final_drupal_dataset")

# ------------------------------------------------------------------
# Utility functions
# ------------------------------------------------------------------
def load_jsonl(fp: Path):
    data = []
    with fp.open('r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                data.append(json.loads(line))
    return data

def hash_pair(p, c):
    return hashlib.sha256((p + c).encode('utf-8')).hexdigest()

# ------------------------------------------------------------------
# Main pipeline
# ------------------------------------------------------------------
def main(raw_path: str = str(REAL_PATH),
         synth_path: str = str(SYNTH_PATH),
         out_dir: str = str(OUT_PATH)):
    raw = load_jsonl(Path(raw_path))
    synth = load_jsonl(Path(synth_path))
    all_data = raw + synth
    print(f"Loaded {len(raw)} real + {len(synth)} synthetic = {len(all_data)} total")

    # 1️⃣ Deduplication
    seen = set()
    uniq = []
    for entry in tqdm(all_data, desc="Dedup"):
        h = hash_pair(entry["prompt"], entry["completion"])
        if h not in seen:
            seen.add(h)
            uniq.append(entry)
    print(f"Unique after dedup: {len(uniq)}")

    # 2️⃣ Token-length filter
    tokenizer = AutoTokenizer.from_pretrained(TOKENIZER_NAME, use_fast=True)
    filtered = []
    for ex in tqdm(uniq, desc="Token-len filter"):
        tokens = tokenizer.encode(ex["prompt"] + ex["completion"], truncation=False)
        if len(tokens) <= MAX_TOKENS:
            filtered.append(ex)
    print(f"After token-len filter: {len(filtered)}")

    # 3️⃣ Shuffle & split
    random.shuffle(filtered)
    n = len(filtered)
    train = filtered[:int(0.90 * n)]
    val   = filtered[int(0.90 * n):int(0.95 * n)]
    test  = filtered[int(0.95 * n):]

    # 4️⃣ Convert to 🤗 Datasets and save
    def to_hf(ds):
        return Dataset.from_dict({
            "prompt": [e["prompt"] for e in ds],
            "completion": [e["completion"] for e in ds]
        })

    hf_train = to_hf(train)
    hf_val   = to_hf(val)
    hf_test  = to_hf(test)

    ds = DatasetDict({
        "train": hf_train,
        "validation": hf_val,
        "test": hf_test
    })

    out_path = Path(out_dir)
    ds.save_to_disk(str(out_path))
    print(f"✅  Dataset saved to {out_path}")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", default=str(REAL_PATH))
    parser.add_argument("--synthetic", default=str(SYNTH_PATH))
    parser.add_argument("--out", default=str(OUT_PATH))
    args = parser.parse_args()
    main(args.raw, args.synthetic, args.out)
