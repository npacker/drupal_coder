# file: generate_synthetic.py
import json, pathlib, time, random, sys
import openai  # OpenAI‑compatible client that talks to vLLM
from tqdm import tqdm
from synthetic_tasks import TASKS

# vLLM endpoint (adjust if you used a different port)
openai.api_base = "http://localhost:8000/v1"
openai.api_key = "dummy"   # not used by vLLM

MODEL = "mistral-large-7b-instruct"  # name you gave to vLLM
MAX_TOKENS = 1500
TEMPERATURE = 0.7
TOP_P = 0.95

OUT_FILE = pathlib.Path('~/drupal-src/synthetic_dataset.jsonl').expanduser()
NUM_PER_TASK = 3   # generate 3 variations per task for diversity

def chat_completion(prompt):
    # Build OpenAI chat request
    resp = openai.ChatCompletion.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
        top_p=TOP_P,
        stop=None,
    )
    return resp.choices[0].message.content.strip()

def is_valid_php(code):
    """Quick syntax check – runs php -l (lint) in a sandbox."""
    import subprocess, shlex, tempfile, os
    with tempfile.NamedTemporaryFile('w', suffix='.php', delete=False) as tf:
        tf.write(code)
        tf.flush()
        tf_name = tf.name
    try:
        result = subprocess.run(['php', '-l', tf_name],
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE,
                                timeout=5,
                                check=False)
        ok = b'No syntax errors detected' in result.stdout
    except Exception:
        ok = False
    finally:
        os.unlink(tf_name)
    return ok

def main():
    out = open(OUT_FILE, 'w')
    for task in tqdm(TASKS, desc="Generating synthetic examples"):
        for i in range(NUM_PER_TASK):
            # Occasionally add a few-shot prompt to improve quality
            few_shot = ""
            if random.random() < 0.3:
                # Pick a random real example from the existing dataset
                # (You can load a few lines from drupal_dataset_train.jsonl)
                # For brevity we use a static example here.
                few_shot = (
                    "User: Write a Drupal hook implementation for hook_form_alter that adds a CSS class.\n"
                    "Assistant: <?php\nfunction mymodule_form_alter(&$form, \\Drupal\\Core\\Form\\FormStateInterface $form_state, $form_id) {\n"
                    "  if ($form_id == 'user_register_form') {\n"
                    "    $form['#attributes']['class'][] = 'my-custom-class';\n"
                    "  }\n"
                    "}\n"
                )
            prompt = f"{few_shot}\nUser: {task}\nAssistant:"
            try:
                completion = chat_completion(prompt)
                # Simple validation – keep only PHP code for PHP tasks
                if "function" in task.lower() or "hook_" in task.lower():
                    if not is_valid_php(completion):
                        # discard and retry once
                        completion = chat_completion(prompt)
                        if not is_valid_php(completion):
                            continue
                # Build chat record
                record = {
                    "messages": [
                        {"role": "user", "content": task},
                        {"role": "assistant", "content": completion}
                    ]
                }
                out.write(json.dumps(record) + "\n")
            except Exception as e:
                print(f"⚠️  Failed for task {task!r}: {e}", file=sys.stderr)
                continue
            time.sleep(0.05)  # be gentle on the server
    out.close()
    print(f"✅ Synthetic data written to {OUT_FILE}")

if __name__ == '__main__':
    main()
