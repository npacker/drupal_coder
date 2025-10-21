# --------------------------------------------------------------
# generate_synthetic.py
# --------------------------------------------------------------
import json, random, os, sys, time
import httpx
from tqdm.auto import tqdm
from pathlib import Path
from prompt_templates import generate_all

# ------------------------------------------------------------------
# 1️⃣ vLLM inference client
# ------------------------------------------------------------------
API_URL = "http://127.0.0.1:8000/v1/completions"
HEADERS = {"Content-Type": "application/json"}

def generate_one(prompt: str,
                 max_new_tokens: int = 1024,
                 temperature: float = 0.8,
                 top_p: float = 0.95,
                 stop: list = None) -> str:
    payload = {
        "model": "starcoder2-15b-instruct",
        "prompt": prompt,
        "max_tokens": max_new_tokens,
        "temperature": temperature,
        "top_p": top_p,
        "stop": stop or ["\n\n", "?>", "?>\n"],
        "presence_penalty": 0.0,
        "frequency_penalty": 0.0,
        "stream": False,
    }
    resp = httpx.post(API_URL, json=payload, headers=HEADERS, timeout=120.0)
    resp.raise_for_status()
    data = resp.json()
    # vLLM returns a list of choices
    return data["choices"][0]["text"]

# ------------------------------------------------------------------
# 2️⃣ Lint helper (same as before)
# ------------------------------------------------------------------
def php_lint(code: str) -> bool:
    import subprocess, tempfile, os
    with tempfile.NamedTemporaryFile('w', suffix='.php', delete=False) as tmp:
        tmp.write(code)
        tmp_path = tmp.name
    result = subprocess.run(['php', '-l', tmp_path],
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            text=True)
    os.unlink(tmp_path)
    return result.returncode == 0

# ------------------------------------------------------------------
# 3️⃣ Main loop
# ------------------------------------------------------------------
def main(out_path: str,
         n_per_prompt_type: int = 200,
         batch_size: int = 8,
         max_attempts: int = 3):
    out_file = Path(out_path)
    # Load or generate prompt pool
    prompt_pool = generate_all(n_per_prompt_type)  # list of dicts {"prompt": "..."}
    random.shuffle(prompt_pool)

    # Use a simple JSONL writer
    with out_file.open('a', encoding='utf-8') as fout:
        for i in tqdm(range(0, len(prompt_pool), batch_size), desc="Generating batches"):
            batch = prompt_pool[i:i+batch_size]
            # Send each prompt individually (vLLM can do batched calls, but keep it simple)
            for entry in batch:
                prompt = entry["prompt"]
                # Try a few times if lint fails
                for attempt in range(max_attempts):
                    try:
                        completion = generate_one(prompt)
                        # Strip surrounding whitespace / code fences
                        completion = completion.strip()
                        # Basic quality filter: length & lint
                        if len(completion) < 30:
                            raise ValueError("Too short")
                        if not php_lint(completion):
                            raise ValueError("Lint failed")
                        # Write out
                        fout.write(json.dumps({"prompt": prompt,
                                              "completion": completion},
                                            ensure_ascii=False) + "\n")
                        break  # success -> break attempts loop
                    except Exception as e:
                        if attempt == max_attempts - 1:
                            # Give up on this prompt
                            print(f"[WARN] Failed after {max_attempts} attempts for prompt: {prompt[:80]}... ({e})")
                        else:
                            # back‑off a bit
                            time.sleep(0.5 + random.random())
    print(f"✅  Synthetic data written to {out_path}")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=r"C:\data\synthetic.jsonl")
    parser.add_argument("--n_per_type", type=int, default=200)
    parser.add_argument("--batch", type=int, default=8)
    args = parser.parse_args()
    main(args.out, args.n_per_type, args.batch)
