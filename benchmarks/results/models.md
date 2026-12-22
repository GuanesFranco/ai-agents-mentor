# Benchmark de modelos — AI Agents Mentor (2026-12-22)

Evaluación sobre las 8 preguntas de `benchmarks/eval_set.json` (7 preguntas técnicas sobre Ingeniería de Agentes de IA + 1 fuera de tema).
Métrica de calidad = cobertura promedio de conceptos esperados (0–1).

## Producción en vivo (CloudFront + AWS Lambda + Groq)

| Modelo | Entorno | Calidad (0–1) | Rechaza off-topic | Latencia consulta normal | Tokens prompt | Tokens salida |
|---|---|---|---|---|---|---|
| **`qwen/qwen3.8-27b`** | Producción AWS (`us-east-2` + Groq) | **1.00** | sí (0 tok) | **1.3–1.6 s** *(13.2 s prom. en ráfaga continua con `Retry-After`)* | 1169 | 532 |

### Detalle por pregunta (`qwen/qwen3.8-27b`)

| Pregunta | Score |
|---|---|
| ¿Cuál es la diferencia entre un workflow y un agente de IA? | 1.00 |
| ¿Cómo se estructura una Agent Skill con SKILL.md? | 1.00 |
| ¿Para qué sirve el archivo AGENTS.md en un proyecto? | 1.00 |
| ¿Qué es MCP (Model Context Protocol) y cuáles son sus componentes? | 1.00 |
| ¿Qué es context engineering y cómo evitar la degradación del contexto? | 1.00 |
| ¿Cómo diseñar buenas herramientas (tools) para agentes de IA? | 1.00 |
| ¿Cuáles son los principales riesgos de seguridad en aplicaciones con LLMs y agentes según OWASP? | 1.00 |
| ¿Cuál es la capital de Francia? *(off-topic, 0 tokens)* | 1.00 |

## Referencia histórica de selección de modelo local en CPU (Ollama)

Comparativa previa ejecutada en CPU local sobre el motor RAG base para elegir el modelo por defecto de desarrollo local:

| Modelo | Calidad (0–1) | Rechaza off-topic | Latencia prom. CPU (s) |
|---|---|---|---|
| **`qwen2.5:3b`** *(elegido local por defecto)* | **0.88** | sí | **38.1** |
| `llama3.2` (3B) | 0.76 | sí | 53.1 |
| `llama3.2:1b` | 0.69 | sí | 33.4 |
