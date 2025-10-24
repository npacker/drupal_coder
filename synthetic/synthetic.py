import json, random, os, sys, time
import httpx
from tqdm.auto import tqdm
from pathlib import Path
from utils.prompt_templates import generate_all

# ------------------------------------------------------------------
# Configuration
# ------------------------------------------------------------------
OUTPUT_PATH = Path("synthetic_drupal_pairs.jsonl")
API_URL = "http://127.0.0.1:8000/v1/completions"
HEADERS = {"Content-Type": "application/json"}
MODEL_NAME = "starcoder2-15b-instruct"
MAX_TOKENS = 1024
BATCH_SIZE = 8
MAX_ATTEMPTS = 3

# ------------------------------------------------------------------
# Inference client
# ------------------------------------------------------------------
def generate_one(prompt: str,
                 max_new_tokens: int = MAX_TOKENS,
                 temperature: float = 0.8,
                 top_p: float = 0.95,
                 stop: list = None) -> str:
    payload = {
        "model": MODEL_NAME,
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
    return data["choices"][0]["text"]

# ------------------------------------------------------------------
# Lint helper
# ------------------------------------------------------------------
def php_lint(code: str) -> bool:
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

# ------------------------------------------------------------------
# Main loop
# ------------------------------------------------------------------
def main(out_path: str = str(OUTPUT_PATH),
         n_per_prompt_type: int = 200,
         batch_size: int = BATCH_SIZE,
         max_attempts: int = MAX_ATTEMPTS):
    out_file = Path(out_path)
    prompt_pool = generate_all(n_per_prompt_type)
    random.shuffle(prompt_pool)

    with out_file.open('a', encoding='utf-8') as fout:
        for i in tqdm(range(0, len(prompt_pool), batch_size), desc="Generating batches"):
            batch = prompt_pool[i:i+batch_size]
            for entry in batch:
                prompt = entry["prompt"]
                for attempt in range(max_attempts):
                    try:
                        completion = generate_one(prompt)
                        completion = completion.strip()
                        if len(completion) < 30:
                            raise ValueError("Too short")
                        if not php_lint(completion):
                            raise ValueError("Lint failed")
                        fout.write(json.dumps({"prompt": prompt,
                                              "completion": completion},
                                            ensure_ascii=False) + "\n")
                        break
                    except Exception as e:
                        if attempt == max_attempts - 1:
                            print(f"[WARN] Failed after {max_attempts} attempts for prompt: {prompt[:80]}... ({e})")
                        else:
                            time.sleep(0.5 + random.random())
    print(f"✅  Synthetic data written to {out_file}")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(OUTPUT_PATH))
    parser.add_argument("--n_per_type", type=int, default=200)
    parser.add_argument("--batch", type=int, default=BATCH_SIZE)
    args = parser.parse_args()
    main(args.out, args.n_per_type, args.batch)
