"""Optional local terminal client. This uses the same model path as evaluate.py."""

from pathlib import Path

from evaluate import request
from kb.sync_store import connect, get_api_key, get_model, get_store_name


def main():
    model = get_model()
    store = get_store_name()
    if not store and Path("runs/store.txt").exists():
        store = Path("runs/store.txt").read_text().strip()
    if not (get_api_key() and model and store):
        raise SystemExit(
            "Set GEMINI_API_KEY, GEMINI_MODEL and FILE_SEARCH_STORE_NAME first."
        )
    client = connect()
    history = []
    print("Live API calls. Use /new to reset the session and /quit to leave.")
    while True:
        try:
            question = input("You > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question == "/quit":
            break
        if question == "/new":
            history.clear()
            continue
        if not question:
            continue
        result = request(client, model, store, question, history[-8:])
        print(result["answer"])
        print("Retrieved IDs:", result["retrieved_ids"])
        history.extend(
            [
                {"role": "user", "content": question},
                {"role": "assistant", "content": result["answer"]},
            ]
        )


if __name__ == "__main__":
    main()
