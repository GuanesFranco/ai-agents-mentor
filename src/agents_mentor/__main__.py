"""CLI: `python -m agents_mentor ingest` | `python -m agents_mentor serve`."""

import argparse
import logging

from agents_mentor.config import get_settings


def main() -> None:
    p = argparse.ArgumentParser(prog="agents_mentor")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ingest", help="Procesa los PDF de data/raw e indexa en ChromaDB")
    s = sub.add_parser("serve", help="Levanta la API + UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    args = p.parse_args()

    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(levelname)s %(message)s")
    if args.cmd == "ingest":
        from agents_mentor.ingestion.pipeline import ingest
        from agents_mentor.storage.vectorstore import FastEmbedder

        n = ingest(settings, FastEmbedder(settings.embedding_model))
        print(f"Indexados {n} chunks en {settings.chroma_dir}")
    else:
        import uvicorn

        uvicorn.run("agents_mentor.api.main:app_factory", factory=True, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
