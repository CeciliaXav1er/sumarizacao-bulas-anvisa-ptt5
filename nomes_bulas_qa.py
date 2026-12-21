"""Salva os medicamentos do bulas_qa em prioridade.txt, para serem coletados primeiro."""
from pathlib import Path

from datasets import load_dataset

ds = load_dataset("recogna-nlp/bulas_qa", split="train")
nomes = sorted({x.strip() for x in ds["medicine_name"]})
Path(__file__).with_name("prioridade.txt").write_text("\n".join(nomes) + "\n", encoding="utf-8")
print(len(ds), "linhas e", len(nomes), "nomes salvos. Primeiros:", nomes[:5])
