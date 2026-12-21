"""Baixa as bulas do paciente (vp) e do profissional (vps) do Bulário da Anvisa.

    python3 coletar.py --n 1       # primeiro teste
    python3 coletar.py --n 10      # deixa o banco com mais 10 medicamentos

Pode parar com Ctrl+C e rodar de novo: continua de onde parou.
Os endereços da API foram documentados pelo projeto buladiff (licença MIT).
"""
import argparse
import csv
import datetime as dt
import hashlib
import os
import random
import sqlite3
import sys
import time
import unicodedata
from pathlib import Path

import requests

BASE = os.environ.get("BULARIO_BASE", "https://consultas.anvisa.gov.br/api/consulta")
HEADERS = {
    "Authorization": "Guest",  # acesso de visitante, o mesmo da página pública
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://consultas.anvisa.gov.br/",
    "User-Agent": "coleta-academica-bulas/1.0 (trabalho de disciplina, UFMA)",
}
PASTA = Path(__file__).resolve().parent
PAUSA = float(os.environ.get("BULARIO_PAUSA", "1"))  # segundos entre requisições
CHAVE = {"vp": "idBulaPaciente", "vps": "idBulaProfissional"}


class Bloqueio(Exception):
    """A Anvisa recusou o acesso. O programa para, não tenta contornar."""


class Api:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update(HEADERS)
        self.ultima = 0.0

    def get(self, caminho, **params):
        for tentativa in range(4):
            time.sleep(max(0, self.ultima + PAUSA - time.monotonic()))
            try:
                r = self.s.get(f"{BASE}/{caminho}", params=params or None, timeout=60)
            except requests.RequestException:
                r = None
            self.ultima = time.monotonic()
            if r is not None and r.status_code < 500 and r.status_code != 429:
                return r
            if tentativa < 3:
                pedido = r.headers.get("Retry-After", "") if r is not None else ""
                time.sleep(max(int(pedido) if pedido.isdigit() else 0, PAUSA * 2 ** (tentativa + 1)))
        raise RuntimeError("sem resposta depois de 4 tentativas")

    def json(self, caminho, **params):
        r = self.get(caminho, **params)
        if r.status_code in (401, 403):
            raise Bloqueio(f"resposta {r.status_code} em {caminho}")
        r.raise_for_status()
        try:
            return r.json()
        except ValueError:
            raise Bloqueio(f"veio uma página no lugar dos dados em {caminho}") from None

    def versao_atual(self, id_produto):
        """A versão mais recente que tem as duas bulas, ou None."""
        h = self.json(f"bulario/{id_produto}", count=5)
        itens = [i for i in h["historico"]["content"] if all(i.get(c) for c in CHAVE.values())]
        return max(itens, key=lambda i: i["dataPublicacao"], default=None)

    def pdfs(self, id_produto):
        """(versão, {'vp': bytes, 'vps': bytes}). Os links expiram em 5 minutos,
        por isso uma recusa no download gera uma nova consulta, uma única vez."""
        for tentativa in range(2):
            versao = self.versao_atual(id_produto)
            if versao is None:
                return None, {}
            saida = {}
            for tipo, chave in CHAVE.items():
                r = self.get(f"medicamentos/arquivo/bula/parecer/{versao[chave]}/?Authorization=")
                if r.status_code in (400, 401, 403):
                    break
                r.raise_for_status()
                if not r.content.startswith(b"%PDF"):
                    raise RuntimeError(f"o arquivo {tipo} não é um PDF")
                saida[tipo] = r.content
            if len(saida) == 2:
                return versao, saida
        raise Bloqueio("os PDFs foram recusados duas vezes")


def normalizar(texto):
    sem_acento = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


def normalizar_pa(texto):
    return ", ".join(sorted(p for p in (normalizar(x) for x in (texto or "").split(",")) if p))


def fila(prioridade):
    """Catálogo em ordem aleatória fixa, com os nomes prioritários na frente."""
    with open(PASTA / "catalogo.csv", encoding="utf-8") as f:
        itens = list(csv.DictReader(f))
    random.Random(42).shuffle(itens)
    nomes = set()
    if prioridade.exists():
        nomes = {normalizar(x) for x in prioridade.read_text(encoding="utf-8").splitlines() if x.strip()}
    return sorted(itens, key=lambda i: normalizar(i["nome"]) not in nomes)


def main():
    ap = argparse.ArgumentParser(description="Coleta de bulas da Anvisa")
    ap.add_argument("--n", type=int, default=1, help="quantos medicamentos novos baixar")
    ap.add_argument("--max-por-pa", type=int, default=2, help="máximo por princípio ativo")
    ap.add_argument("--banco", type=Path, default=PASTA / "bulas.db")
    ap.add_argument("--prioridade", type=Path, default=PASTA / "prioridade.txt")
    a = ap.parse_args()

    db = sqlite3.connect(a.banco)
    db.executescript((PASTA / "schema.sql").read_text(encoding="utf-8"))
    pasta_pdf = a.banco.resolve().parent / "pdfs"
    pasta_pdf.mkdir(exist_ok=True)
    # 'erro' é tentado de novo, mas só no fim da fila; os outros não
    vistos = {x[0] for x in db.execute("SELECT id_produto FROM medicamento WHERE status <> 'erro'")}
    com_erro = {x[0] for x in db.execute("SELECT id_produto FROM medicamento WHERE status='erro'")}
    api, novos, erros_seguidos = Api(), 0, 0

    def salvar(p, status, motivo=None, pa=None, categoria=None):
        db.execute(
            "INSERT OR REPLACE INTO medicamento VALUES (?,?,?,?,?,?,?,?,'api',?)",
            (int(p["id_produto"]), p["registro"], p["nome"], p["empresa"], pa, categoria, status, motivo,
             dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")),
        )

    try:
        for p in sorted(fila(a.prioridade), key=lambda i: int(i["id_produto"]) in com_erro):
            if novos >= a.n:
                break
            idp = int(p["id_produto"])
            if idp in vistos:
                continue
            pa = categoria = None
            try:
                d = api.json(f"medicamento/produtos/codigo/{idp}")
                pa, categoria = normalizar_pa(d.get("principioAtivo")), d.get("categoriaRegulatoria")
                if not pa:
                    raise RuntimeError("a Anvisa não informou o princípio ativo")
                ja = db.execute(
                    "SELECT count(*) FROM medicamento WHERE status='ok' AND principio_ativo=?", (pa,)
                ).fetchone()[0]
                if ja >= a.max_por_pa:
                    salvar(p, "pulado", f"já há {ja} com este princípio ativo", pa, categoria)
                    db.commit()
                    continue
                versao, arquivos = api.pdfs(idp)
                if versao is None:
                    salvar(p, "sem_bula", "não há versão com as duas bulas", pa, categoria)
                    db.commit()
                    print(f"  sem bula  {p['nome']}")
                    continue
                salvar(p, "ok", None, pa, categoria)
                for tipo, conteudo in arquivos.items():
                    destino = pasta_pdf / f"{idp}_{tipo}.pdf"
                    destino.write_bytes(conteudo)
                    db.execute(
                        "INSERT INTO bula (id_produto,tipo,expediente,data_publicacao,arquivo,sha256)"
                        " VALUES (?,?,?,?,?,?)",
                        (idp, tipo, versao.get("expediente"), versao["dataPublicacao"][:10],
                         f"pdfs/{destino.name}", hashlib.sha256(conteudo).hexdigest()),
                    )
                db.commit()
                novos, erros_seguidos = novos + 1, 0
                print(f"[{novos}/{a.n}] {p['nome']} ({pa})")
            except Bloqueio:
                db.rollback()
                raise
            except (RuntimeError, KeyError, TypeError, requests.RequestException) as e:
                db.rollback()
                salvar(p, "erro", f"{type(e).__name__}: {e}"[:300], pa, categoria)
                db.commit()
                erros_seguidos += 1
                print(f"  erro      {p['nome']}: {e}")
                if erros_seguidos >= 5:
                    sys.exit("PAROU: 5 erros seguidos. Veja a coluna 'motivo' no banco.")
    except Bloqueio as e:
        sys.exit(f"PAROU: a Anvisa recusou o acesso ({e}). O que já foi baixado está salvo.")
    except KeyboardInterrupt:
        db.rollback()
        print("\nInterrompido. O que já foi baixado está salvo.")
    print(f"Novos nesta execução: {novos}")


if __name__ == "__main__":
    main()
