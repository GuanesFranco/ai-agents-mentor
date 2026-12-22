# Benchmark de estrategias de memoria (2026-12-21)

Modelo: `llama3.2` · 7 turnos en 2 conversaciones.

| Estrategia | Tokens prompt (total) | Tokens salida | Latencia total (s) | Calidad global | Calidad en seguimientos |
|---|---|---|---|---|---|
| buffer | 7662 | 1102 | 407.1 | 0.86 | 0.80 |
| summary | 7170 | 727 | 248.9 | 0.71 | 0.60 |
| vector | 7366 | 856 | 269.5 | 0.86 | 0.80 |
