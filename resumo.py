"""Mostra a situação do banco: python3 resumo.py"""
import sqlite3
from pathlib import Path

db = sqlite3.connect(Path(__file__).resolve().parent / "bulas.db")
print("Medicamentos por situação:")
for origem, status, n in db.execute(
    "SELECT origem, status, count(*) FROM medicamento GROUP BY 1, 2 ORDER BY 1, 2"
):
    print(f"  {origem:9} {status:9} {n}")
n, pa = db.execute(
    "SELECT count(*), count(DISTINCT principio_ativo) FROM medicamento WHERE status='ok'"
).fetchone()
print(f"Prontos: {n} medicamentos, {pa} princípios ativos")
ruins = db.execute(
    "SELECT count(*) FROM medicamento m WHERE status='ok' AND"
    " (SELECT count(*) FROM bula b WHERE b.id_produto=m.id_produto) <> 2"
).fetchone()[0]
print("Conferência: todos têm as duas bulas" if not ruins else f"ATENÇÃO: {ruins} sem as duas bulas")
