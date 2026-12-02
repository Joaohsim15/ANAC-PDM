"""Faixas de risco, copiadas de api/app/main.py::nivel_risco.

POST /predict na anac-api nao devolve nivel_risco (so PredicaoLote, usada
pelo /predict/lote do Dataflow, tem esse campo) — o BFF recalcula aqui, com
os mesmos limiares, para mostrar ao usuario do frontend.
"""

from __future__ import annotations


def nivel_risco(prob: float) -> str:
    if prob >= 0.60:
        return "alto"
    if prob >= 0.50:
        return "medio"
    return "baixo"
