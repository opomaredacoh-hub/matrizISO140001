"""Carga en un solo paso todos los datos de una evaluación y sus indicadores."""
from __future__ import annotations

from datetime import date

from . import action_plan as ap
from . import compliance_matrix as cm
from . import document_management as dm
from . import legal_matrix as lm
from . import metrics
from .database import Database


def load_bundle(db: Database, eval_id: int, today: date | None = None) -> dict:
    today = today or date.today()
    ev = db.get_evaluation(eval_id)
    if ev is None:
        raise ValueError("La evaluación no existe.")
    matrix = cm.list_matrix(db, eval_id)
    docs = dm.list_documents(db, eval_id, today)
    gaps = ap.list_gaps(db, eval_id)
    legal = lm.list_legal(db, eval_id)
    peso = ev["peso_parcial"]
    return {
        "evaluation": ev, "matrix": matrix, "docs": docs, "gaps": gaps, "legal": legal, "today": today,
        "kpis": metrics.compute_all(matrix, docs, gaps, legal, peso, today),
        "chapter_stats": metrics.chapter_stats(matrix, peso),
    }
