"""Genera un dataset de instrucciones (JSONL) a partir de los chunks indexados.

Cada ejemplo: pregunta sintética (generada con el LLM local) + respuesta basada solo en el chunk.
Sirve de entrada para `train_lora.py`. Uso:  python -m finetune.build_dataset [n_ejemplos] [ruta_salida]
"""

import asyncio
import json
import random
import sys
from pathlib import Path

from agents_mentor.config import get_settings
from agents_mentor.domain.models import Message
from agents_mentor.llm.clients import build_llm
from agents_mentor.storage.vectorstore import get_client, get_docs_collection

OUT = Path(__file__).parent / "dataset.jsonl"
PROMPT = (
    "Dado el siguiente fragmento de documentación de IAM (en inglés), escribí en español UNA pregunta que un "
    "analista de seguridad podría hacer y cuya respuesta esté en el fragmento, y luego la respuesta completa en "
    'español. Formato JSON estricto: {"pregunta": "...", "respuesta": "..."}\n\nFragmento:\n'
)


async def main(n: int, out_path: Path = OUT) -> None:
    s = get_settings()
    docs = get_docs_collection(get_client(s)).get(include=["documents", "metadatas"])
    idx = random.Random(7).sample(range(len(docs["documents"])), min(n, len(docs["documents"])))
    llm = build_llm(s)
    written = 0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for i in idx:
            res = await llm.chat([Message(role="user", content=PROMPT + docs["documents"][i])], max_tokens=400)
            try:
                raw = res.text[res.text.index("{") : res.text.rindex("}") + 1]
                qa = json.loads(raw)
                row = {"context": docs["documents"][i], "question": qa["pregunta"], "answer": qa["respuesta"],
                       "source": docs["metadatas"][i]["source"]}
            except (ValueError, KeyError, json.JSONDecodeError):
                continue  # descartar generaciones malformadas
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            written += 1
    print(f"{written} ejemplos escritos en {out_path}")


if __name__ == "__main__":
    n_arg = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    out_arg = Path(sys.argv[2]) if len(sys.argv) > 2 else OUT
    asyncio.run(main(n_arg, out_arg))
