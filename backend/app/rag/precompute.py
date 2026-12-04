"""Save the vectors of the help articles and example phrases, so the server does not compute them at startup.

Run from backend/:  python -m app.rag.precompute
Texts changed since the last run are simply embedded at startup.
"""
from __future__ import annotations

import numpy as np

from app.config import get_settings
from app.policy.loader import load_policies
from app.policy.render_docs import render_docs
from app.rag.chunker import chunk_markdown
from app.rag.embedder import SAVED_VECTORS, FastEmbedEmbedder
from app.text.intent import load_intent_spec
from app.text.normalize import normalize


def main() -> None:
    data = get_settings().data_dir
    texts = [chunk.text for doc in render_docs(load_policies(data / "policies.yaml"))
             for chunk in chunk_markdown(doc)]
    texts += [normalize(e) for rule in load_intent_spec(data / "intents.yaml").intents for e in rule.exemplars]
    texts = list(dict.fromkeys(texts))
    np.savez_compressed(SAVED_VECTORS, texts=np.array(texts), vectors=FastEmbedEmbedder().embed(texts))
    print(f"saved {len(texts)} vectors to {SAVED_VECTORS}")


if __name__ == "__main__":
    main()
