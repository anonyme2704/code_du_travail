"""
Phase 5a — Audit UE final de la complétude. Pour chaque livre, on fournit à DeepSeek
la liste exhaustive des articles produits + les directives UE pertinentes, et on
demande s'il manque une obligation.
"""
from __future__ import annotations
import json
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pipeline.api_client import call_chat_with_fallback  # noqa: E402
from pipeline import db  # noqa: E402

OUT = ROOT / "legi_travail_libere" / "output"
OUT.mkdir(parents=True, exist_ok=True)

LIVRE_DIRECTIVES = {
    "I":   ["2019/1152 conditions transparentes", "2000/78 non-discrimination", "1999/70 CDD",
            "2008/104 travail intérimaire", "2010/18 congé parental", "92/85 maternité",
            "98/59 licenciement collectif", "2001/23 transferts", "96/71 détachement"],
    "II":  ["2003/88 temps de travail", "2006/54 égalité H/F", "2008/94 insolvabilité",
            "2022/2041 salaires minimaux", "1999/70 CDD"],
    "III": ["89/391 cadre santé-sécurité", "92/85 maternité", "94/33 jeunes",
            "2009/148 amiante", "2013/59 radioprotection", "2004/37 CMR",
            "98/24 agents chimiques", "2003/10 bruit", "2002/44 vibrations",
            "2009/104 équipements de travail", "89/654 lieux de travail",
            "89/656 EPI", "2000/54 agents biologiques"],
    "IV":  ["2002/14 information-consultation", "2009/38 comité d'entreprise européen",
            "98/59 licenciement collectif", "2001/23 transferts", "2001/86 SE",
            "2003/72 SCE"],
    "V":   ["2008/94 insolvabilité (AGS)", "2022/2041 salaires minimaux"],
    "VI":  []
}


SYSTEM_PROMPT = """Tu es un juriste expert en droit social européen, chargé de vérifier la couverture intégrale des directives UE par un nouveau Code du travail français.

Tu reçois la liste complète des articles d'un livre + la liste des directives UE pertinentes. Ta mission :
1. Pour chaque directive listée, vérifier qu'au moins une obligation matérielle qu'elle impose est bien couverte par un article du livre.
2. Identifier les manques explicites (directive non couverte) et recommander un article additionnel.
3. Identifier les éventuels gold-plating (article qui va au-delà du minimum UE — à signaler car le projet vise zéro gold-plating).

Tu réponds UNIQUEMENT en JSON valide."""

USER_TEMPLATE = """**Livre {livre} — {label}**

Articles existants :
{articles_block}

Directives UE pertinentes pour ce livre :
{dirs_block}

---

Vérifie la couverture. Réponds en JSON :
{{
  "couverture_globale": "COMPLETE" | "PARTIELLE" | "INSUFFISANTE",
  "directives_non_couvertes": [
    {{"directive": "ex: 2010/18", "obligation_manquante": "ex: congé parental ≥ 4 mois", "article_recommande": "texte ≤ 5 lignes proposé"}},
    ...
  ],
  "gold_plating_detecte": [
    {{"article_num": "L.X-Y", "raison": "..."}},
    ...
  ],
  "verdict_synthese": "≤ 60 mots"
}}"""

LIVRE_LABELS = {
    "I": "Contrat de travail", "II": "Rémunération et durée",
    "III": "Santé et sécurité", "IV": "Représentation collective",
    "V": "Litiges et chômage", "VI": "Dispositions transitoires",
}


def main():
    conn = sqlite3.connect(db.DB_PATH)
    conn.row_factory = sqlite3.Row
    runs = [r[0] for r in conn.execute(
        "SELECT run_id FROM runs WHERE label='consolidate_travail_v1' ORDER BY run_id"
    ).fetchall()]
    placeholders = ",".join("?" for _ in runs)
    print(f"Runs consolidation : {runs}\n")

    full = {}
    for livre, dirs in LIVRE_DIRECTIVES.items():
        arts = conn.execute(
            f"""SELECT * FROM consolidated_articles
                WHERE run_id IN ({placeholders}) AND livre_cible=?
                ORDER BY titre_cible, art_id""",
            (*runs, livre),
        ).fetchall()
        if not arts:
            print(f"Livre {livre} : aucun article — skip")
            continue

        articles_block = []
        for a in arts:
            line = f"{a['article_num']} ({a['article_titre']}) — UE: {a['conformite_ue'] or '-'}\n  {a['texte'][:200]}"
            articles_block.append(line)
        articles_block = "\n\n".join(articles_block)
        dirs_block = "\n".join(f"- Dir {d}" for d in dirs) or "(aucune)"

        user = USER_TEMPLATE.format(
            livre=livre, label=LIVRE_LABELS[livre],
            articles_block=articles_block, dirs_block=dirs_block,
        )
        msgs = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user}]
        print(f"=== Livre {livre} ({len(arts)} articles, {len(dirs)} directives) ===")
        resp = call_chat_with_fallback(msgs, max_tokens=4000, timeout=180)
        if not resp.ok or not resp.parsed:
            print(f"  ERR : {resp.error}")
            full[livre] = {"error": str(resp.error)}
            continue
        p = resp.parsed
        cov = p.get("couverture_globale", "?")
        manques = p.get("directives_non_couvertes") or []
        gp = p.get("gold_plating_detecte") or []
        synth = p.get("verdict_synthese", "")
        print(f"  Couverture : {cov}")
        print(f"  Directives non couvertes : {len(manques)}")
        for m in manques:
            print(f"    - {m.get('directive')} : {m.get('obligation_manquante')}")
        print(f"  Gold-plating détecté : {len(gp)}")
        for g in gp:
            print(f"    - {g.get('article_num')} : {g.get('raison')}")
        print(f"  Synthèse : {synth}")
        print(f"  ({resp.tokens_in}+{resp.tokens_out}t, {resp.latency_s:.1f}s)\n")
        full[livre] = p

    out_path = OUT / "audit_ue_final.json"
    out_path.write_text(json.dumps(full, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Audit complet écrit : {out_path}")


if __name__ == "__main__":
    main()
