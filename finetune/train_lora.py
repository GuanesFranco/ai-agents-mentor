"""Fine-tuning LoRA (QLoRA 4-bit) de un modelo open source con el dataset IAM. Requiere GPU (p. ej. Colab T4).

    pip install -r finetune/requirements-finetune.txt
    python finetune/train_lora.py --base Qwen/Qwen2.5-1.5B-Instruct --epochs 3

Resultado: adaptador en finetune/out/lora-iam (se puede fusionar y convertir a GGUF para Ollama).
"""

import argparse
import json
from pathlib import Path

import torch
from datasets import Dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer

SYSTEM = "Sos un asistente experto en IAM. Respondé en español, solo con la información del contexto."


def load_rows(path: Path, tok) -> Dataset:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    texts = []
    for r in rows:
        msgs = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"CONTEXTO:\n{r['context']}\n\nPREGUNTA: {r['question']}"},
            {"role": "assistant", "content": r["answer"]},
        ]
        texts.append({"text": tok.apply_chat_template(msgs, tokenize=False)})
    return Dataset.from_list(texts)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="Qwen/Qwen2.5-1.5B-Instruct")
    ap.add_argument("--data", default="finetune/dataset.jsonl")
    ap.add_argument("--out", default="finetune/out/lora-iam")
    ap.add_argument("--epochs", type=int, default=3)
    args = ap.parse_args()

    tok = AutoTokenizer.from_pretrained(args.base)
    bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16)
    model = AutoModelForCausalLM.from_pretrained(args.base, quantization_config=bnb, device_map="auto")
    lora = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
                      target_modules=["q_proj", "k_proj", "v_proj", "o_proj"])
    cfg = SFTConfig(output_dir=args.out, num_train_epochs=args.epochs, per_device_train_batch_size=2,
                    gradient_accumulation_steps=8, learning_rate=2e-4, logging_steps=5, fp16=True,
                    dataset_text_field="text", max_length=1536, report_to="none")
    trainer = SFTTrainer(model=model, args=cfg, train_dataset=load_rows(Path(args.data), tok), peft_config=lora,
                         processing_class=tok)
    trainer.train()
    trainer.save_model(args.out)
    print(f"Adaptador guardado en {args.out}")


if __name__ == "__main__":
    main()
