"""Ridgeway Restaurant Supply order reader.

Sends one customer email to Claude and prints the order lines it returns.

System prompt = order-prompt.txt, then catalog.csv, then
standing-orders.csv (all in this folder). The user message is the customer's
email address followed by the email text.

Example:
    .venv\\Scripts\\python.exe week-07\\ridgeway\\orders.py --from orders@blueherondiner.example --email "Just send our usual order. Thanks!"
    .venv\\Scripts\\python.exe week-07\\ridgeway\\orders.py --from ... --email "..." --model claude-haiku-5-5

The API key is read from API-Key.txt in the folder above the repository.
It is never printed or written to a file.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import anthropic

HERE = Path(__file__).resolve().parent          # week-07/ridgeway
RIDGEWAY = HERE
KEY_FILE = HERE.parent.parent.parent / "API-Key.txt"   # folder above the repo

DEFAULT_MODEL = "claude-sonnet-5"
MAX_TOKENS = 16000


def build_system_prompt() -> str:
    prompt = (RIDGEWAY / "order-prompt.txt").read_text(encoding="utf-8").strip()
    catalog = (RIDGEWAY / "catalog.csv").read_text(encoding="utf-8").strip()
    standing = (RIDGEWAY / "standing-orders.csv").read_text(encoding="utf-8").strip()
    return (
        f"{prompt}\n\n"
        f"Catalog (catalog.csv):\n{catalog}\n\n"
        f"Standing orders (standing-orders.csv):\n{standing}\n"
    )


def read_api_key() -> str:
    if not KEY_FILE.exists():
        sys.exit(f"API key file not found: {KEY_FILE}")
    key = KEY_FILE.read_text(encoding="utf-8").strip()
    if not key:
        sys.exit(f"API key file is empty: {KEY_FILE}")
    return key


def strip_code_fence(text: str) -> str:
    """Remove a ```json ... ``` (or plain ```) fence around the reply, if there is one."""
    text = text.strip()
    if text.startswith("```"):
        first_newline = text.find("\n")
        text = text[first_newline + 1:] if first_newline != -1 else ""
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    return text.strip()


def make_client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=read_api_key())


def user_message(sender: str, email: str) -> str:
    return f"From: {sender}\n\n{email}"


def read_order(client: anthropic.Anthropic, sender: str, email: str, model: str) -> dict:
    """Send one email to Claude. Returns the reply text, token counts, and seconds."""
    start = time.perf_counter()
    response = client.messages.create(
        model=model,
        max_tokens=MAX_TOKENS,
        system=build_system_prompt(),
        messages=[{"role": "user", "content": user_message(sender, email)}],
    )
    seconds = time.perf_counter() - start
    reply = "".join(b.text for b in response.content if b.type == "text").strip()
    return {
        "reply": reply,
        "refused": response.stop_reason == "refusal",
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
        "seconds": seconds,
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Read one emailed order with Claude.")
    parser.add_argument("--from", dest="sender", required=True,
                        help="the customer's email address")
    parser.add_argument("--email", required=True,
                        help="the text of the customer's email")
    parser.add_argument("--model", default=DEFAULT_MODEL,
                        help=f"Claude model ID (default {DEFAULT_MODEL})")
    args = parser.parse_args()

    result = read_order(make_client(), args.sender, args.email, args.model)
    if result["refused"]:
        print("Claude declined this request (stop_reason: refusal).")
    reply = result["reply"]

    # Strip a code fence if the model added one, then pretty-print the JSON.
    # If it still doesn't parse, show the reply exactly as sent.
    try:
        print(json.dumps(json.loads(strip_code_fence(reply)), indent=2))
    except json.JSONDecodeError:
        print(reply)

    print()
    print(f"Input tokens:  {result['input_tokens']}")
    print(f"Output tokens: {result['output_tokens']}")
    print(f"Seconds:       {result['seconds']:.2f}")


if __name__ == "__main__":
    main()
