# file: generate_synthetic.py
import json, time, random, pathlib, os, tqdm, requests
from synthetic_templates import generate_prompt

# ----------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------
OUTPUT_PATH = pathlib.Path("synthetic_drupal_pairs.jsonl")
API_URL = "http://localhost:8000/v1/chat/completions"   # vLLM server
MODEL_NAME = "mistral-7b-instruct"                     # just for logging
MAX_TOKENS = 1024
TEMPERATURE = 0.7
N_SAMPLES = 2000            # total synthetic pairs you want
BATCH_SIZE = 10             # vLLM can handle a few prompts at once

def call_vllm(prompts):
    """Send a batch of prompts to the vLLM OpenAI endpoint."""
    messages = [{"role": "user", "content": p} for p in prompts]
    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "max_tokens": MAX_TOKENS,
        "temperature": TEMPERATURE,
        "n": 1,
        "stream": False,
    }
    response = requests.post(API_URL, json=payload, timeout=120)
    response.raise_for_status()
    data = response.json()
    # data['choices'] is a list of length = len(prompts) * n
    completions = [c["message"]["content"] for c in data["choices"]]
    return completions

def main():
    generated = 0
    with OUTPUT_PATH.open("w", encoding="utf-8") as f:
        pbar = tqdm.tqdm(total=N_SAMPLES, desc="Generating synthetic")
        while generated < N_SAMPLES:
            batch_prompts = [generate_prompt() for _ in range(BATCH_SIZE)]
            try:
                completions = call_vllm(batch_prompts)
            except Exception as e:
                print(f"⚠️  API error: {e} – retry in 5 s")
                time.sleep(5)
                continue

            for prompt, completion in zip(batch_prompts, completions):
                # Basic sanity filters
                if not completion.strip():
                    continue
                # Skip if completion is just a short echo
                if len(completion.splitlines()) < 3:
                    continue
                # Write JSONL
                f.write(json.dumps({
                    "prompt": prompt,
                    "completion": completion,
                    "metadata": {"type": "synthetic", "template": "generated"}
                }) + "\n")
                generated += 1
                pbar.update(1)
                if generated >= N_SAMPLES:
                    break
    print(f"✅ Finished – {generated} synthetic pairs written to {OUTPUT_PATH}")

if __name__ == "__main__":
    main()
