import json, pathlib, hashlib
from datasets import Dataset, DatasetDict, concatenate_datasets, load_dataset

REAL_PATH = pathlib.Path("drupal_pairs.jsonl")
SYNTH_PATH = pathlib.Path("synthetic_drupal_pairs.jsonl")
OUT_PATH = pathlib.Path("final_drupal_dataset")

def hash_pair(prompt, completion):
    return hashlib.sha256((prompt + completion).encode()).hexdigest()

def load_jsonl(p):
    ds = load_dataset("json", data_files=str(p), split="train")
    return ds

def filter_and_dedup(ds):
    # 1️⃣ Remove empty / too‑short entries
    ds = ds.filter(lambda x: len(x["prompt"].strip()) > 10 and len(x["completion"].strip()) > 10)

    # 2️⃣ Token‑budget filter (unsloth works best with < 1024 tokens per side)
    def token_len(txt):
        # Very rough: 1 token ≈ 4 characters for code; adjust if you have a tokenizer later
        return len(txt) // 4
    ds = ds.filter(lambda x: token_len(x["prompt"]) <= 1024 and token_len(x["completion"]) <= 1024)

    # 3️⃣ Deduplication by hash
    hashes = set()
    keep = []
    for i, row in enumerate(ds):
        h = hash_pair(row["prompt"], row["completion"])
        if h not in hashes:
            hashes.add(h)
            keep.append(i)
    ds = ds.select(keep)
    return ds

def main():
    real = load_jsonl(REAL_PATH)
    synth = load_jsonl(SYNTH_PATH)

    print(f"Real pairs: {len(real)}")
    print(f"Synthetic pairs: {len(synth)}")

    # Optional: down‑sample synthetic to a target ratio (e.g. 1:1)
    target_ratio = 1.0
    max_synth = int(len(real) * target_ratio)
    if len(synth) > max_synth:
        synth = synth.shuffle(seed=42).select(range(max_synth))
        print(f"Down‑sampled synthetic to {len(synth)} (ratio {target_ratio})")

    combined = concatenate_datasets([real, synth])
    print(f"Combined before filtering: {len(combined)}")
    final = filter_and_dedup(combined)
    print(f"Final dataset size after cleaning: {len(final)}")

    # Save in HF format (sharded JSONL + metadata)
    final.save_to_disk(str(OUT_PATH))
    print(f"✅ Dataset saved to {OUT_PATH}")

if __name__ == "__main__":
    main()
