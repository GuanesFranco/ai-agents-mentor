# Experimento opcional: Fine-Tuning con QLoRA

Este directorio complementa la arquitectura **RAG** (solución principal en producción) con un pipeline reproducible de **fine-tuning QLoRA (4-bit)** sobre un modelo open source (`Qwen/Qwen2.5-1.5B-Instruct` por defecto).

## ¿Cuándo usar RAG vs. Fine-Tuning (LoRA)?

| Aspecto | RAG (arquitectura principal) | QLoRA (experimento) |
|---|---|---|
| Actualización de PDFs | Instantánea (`python -m agents_mentor ingest`) | Requiere reentrenar |
| Trazabilidad / citas | Cita documento, página y score | No garantiza citas exactas |
| Riesgo de alucinación | Bajo (solo responde con contexto) | Mayor si se memorizan hechos |
| Mejor uso | Conocimiento factual cambiante | Estilo, idioma y apego estricto al formato |

Por eso el bot usa **RAG** como fuente de verdad y **QLoRA** se incluye como experimento separado para adaptar estilo/instrucciones en español.

## Archivos

- `build_dataset.py`: genera pares sintéticos `(context, question, answer, source)` en JSONL usando el LLM local sobre los chunks indexados en ChromaDB.
- `sample_dataset.jsonl`: muestra real de ejemplos generados con `qwen2.5:3b` a partir de los PDF de `data/raw/`.
- `train_lora.py`: script de entrenamiento QLoRA (NF4, `r=16`, `lora_alpha=32`) con `peft` + `trl`.
- `requirements-finetune.txt`: dependencias de entrenamiento (requiere GPU).
- `Modelfile.example`: plantilla para importar el modelo fusionado en formato GGUF dentro de Ollama.

## Pasos para reproducir (Google Colab con GPU T4 gratuita)

1. Generar el dataset completo localmente (o en Colab con un modelo local):

   ```bash
   python -m finetune.build_dataset 200 finetune/dataset.jsonl
   ```

2. Instalar dependencias de GPU y entrenar el adaptador LoRA:

   ```bash
   pip install -r finetune/requirements-finetune.txt
   python finetune/train_lora.py --base Qwen/Qwen2.5-1.5B-Instruct --data finetune/dataset.jsonl --epochs 3
   ```

3. Fusionar el adaptador con el modelo base, cuantizar a GGUF (p. ej. con `llama.cpp` `convert_hf_to_gguf.py` + `llama-quantize` a `Q4_K_M`) e importarlo en Ollama:

   ```bash
   ollama create agents-mentor-lora -f finetune/Modelfile.example
   ```

4. Apuntar el bot al nuevo modelo en `.env`:

   ```bash
   LLM_MODEL=agents-mentor-lora
   ```
