"""Download Qwen3-ASR weights into models/ (not committed to git)."""
import argparse

from huggingface_hub import snapshot_download


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="Qwen/Qwen3-ASR-0.6B")
    parser.add_argument("--out", default="models/Qwen3-ASR-0.6B")
    args = parser.parse_args()

    path = snapshot_download(repo_id=args.model, local_dir=args.out)
    print(f"Model saved to {path}")


if __name__ == "__main__":
    main()
