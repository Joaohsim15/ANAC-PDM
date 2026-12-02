"""Le o contrato de features para o React montar o formulario.

O BFF nao mantem uma copia dos 19 campos: schemas/features.json e a fonte
unica da verdade (ver CLAUDE.md), e aqui so a lemos. A validacao de
autoridade do payload continua sendo o 422 da anac-api, nao algo que o BFF
reimplementa.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

def _parent(path: Path, n: int) -> Path | None:
    try:
        return path.parents[n]
    except IndexError:
        return None


# Na imagem Docker o contrato e copiado para /app/schemas (irmao de /app/app,
# so 2 niveis acima deste arquivo); em desenvolvimento, fica na raiz do
# repositorio, quatro niveis acima (frontend/bff/app/schema.py -> frontend/bff
# -> frontend -> raiz). A arvore da imagem e mais rasa que a do repositorio,
# entao o indice mais profundo pode nao existir — _parent() evita o IndexError
# em vez de deixar a importacao do modulo quebrar por isso.
_RAIZ = Path(__file__).resolve()
_DEFAULT_PATHS = tuple(
    p / "schemas" / "features.json" for p in (_parent(_RAIZ, 1), _parent(_RAIZ, 3)) if p is not None
)


def load_contract(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    candidates = [Path(path)] if path else [Path(p) for p in _DEFAULT_PATHS]
    env_path = os.environ.get("FEATURES_CONTRACT_PATH")
    if env_path and not path:
        candidates.insert(0, Path(env_path))
    for candidate in candidates:
        if candidate.is_file():
            with candidate.open(encoding="utf-8") as f:
                return json.load(f)
    raise FileNotFoundError(f"schemas/features.json nao encontrado em {candidates}")
