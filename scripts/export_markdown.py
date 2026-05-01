"""
Phase 4b — Export du Code du travail libéré au format Markdown.

Lit la table consolidated_articles (runs 89 + 90) et produit
legi_travail_libere/output/code_travail_libere.md, lisible et publiable.
"""
from __future__ import annotations
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pipeline import db  # noqa: E402

OUT = ROOT / "legi_travail_libere" / "output"
OUT.mkdir(parents=True, exist_ok=True)

LIVRE_LABELS = {
    "I": "Contrat de travail",
    "II": "Rémunération et durée du travail",
    "III": "Santé et sécurité au travail",
    "IV": "Représentation collective",
    "V": "Litiges, contrôle et articulation",
    "VI": "Dispositions transitoires",
}

TITRE_LABELS = {
    "I.1": "Formation du contrat",
    "I.2": "Exécution du contrat",
    "I.3": "Suspension du contrat",
    "I.4": "Rupture du contrat",
    "I.5": "Détachement et situations particulières",
    "II.1": "Rémunération",
    "II.2": "Durée du travail",
    "II.3": "Congés",
    "III.1": "Obligations générales et risques",
    "III.2": "Risques spécifiques (amiante, CMR, rayonnements)",
    "III.3": "Lieux de travail",
    "III.4": "Inspection du travail",
    "III.5": "Droit de retrait et danger imminent",
    "III.6": "Travailleurs vulnérables",
    "IV.1": "Conventions collectives",
    "IV.2": "Représentation à la demande",
    "IV.3": "Syndicats",
    "IV.4": "Grève",
    "IV.5": "Information-consultation (planchers UE)",
    "IV.6": "Dispositions diverses",
    "IV.7": "Dispositions diverses",
    "V.1": "Conseil de prud'hommes",
    "V.2": "Articulation assurance chômage",
    "V.3": "Sanctions",
    "VI": "Dispositions transitoires",
}


def main():
    conn = sqlite3.connect(db.DB_PATH)
    conn.row_factory = sqlite3.Row

    runs = conn.execute(
        "SELECT run_id FROM runs WHERE label='consolidate_travail_v1' ORDER BY run_id"
    ).fetchall()
    run_ids = [r["run_id"] for r in runs]
    if not run_ids:
        print("Aucun run de consolidation trouvé.")
        return
    placeholders = ",".join("?" for _ in run_ids)
    print(f"Lecture des runs consolidate : {run_ids}")

    arts = conn.execute(
        f"""
        SELECT * FROM consolidated_articles
        WHERE run_id IN ({placeholders})
        ORDER BY livre_cible, titre_cible, art_id
        """,
        run_ids,
    ).fetchall()
    print(f"Articles à exporter : {len(arts)}")

    by_lt: dict[tuple[str, str], list] = {}
    for a in arts:
        by_lt.setdefault((a["livre_cible"], a["titre_cible"]), []).append(a)

    md = []
    md.append("# Code du travail libéré")
    md.append("")
    md.append("> Réécriture du Code du travail français en version flexicurité-conforme-UE, "
              "produite par classification + audit + réécriture + consolidation LLM "
              "(DeepSeek Flash) sur la base de l'audit Milei initial.")
    md.append("")
    md.append(f"**Total : {len(arts)} articles** issus de la consolidation de "
              f"{sum(1 for r in conn.execute('SELECT 1 FROM rewrites WHERE json_ok=1 AND decision IN (\"REECRIRE\",\"CONSERVER\",\"FUSIONNER\") AND livre_cible IS NOT NULL').fetchall())} "
              "réécritures préparatoires, elles-mêmes issues du traitement de "
              "**3 169 sections-feuilles du Code du travail actuel** (45 739 articles).")
    md.append("")
    md.append("## Sommaire")
    md.append("")
    livres = sorted({a["livre_cible"] for a in arts})
    for lv in livres:
        n_lv = sum(1 for a in arts if a["livre_cible"] == lv)
        md.append(f"- **Livre {lv}** — {LIVRE_LABELS.get(lv, '?')} ({n_lv} articles)")
        titres_lv = sorted({a["titre_cible"] for a in arts if a["livre_cible"] == lv})
        for tt in titres_lv:
            n_tt = sum(1 for a in arts if a["titre_cible"] == tt)
            md.append(f"  - {tt} — {TITRE_LABELS.get(tt, '?')} ({n_tt} art.)")
    md.append("")

    md.append("---")
    md.append("")

    for lv in livres:
        md.append(f"# Livre {lv} — {LIVRE_LABELS.get(lv, '?')}")
        md.append("")
        titres_lv = sorted({a["titre_cible"] for a in arts if a["livre_cible"] == lv})
        for tt in titres_lv:
            md.append(f"## Titre {tt} — {TITRE_LABELS.get(tt, '?')}")
            md.append("")
            for a in by_lt[(lv, tt)]:
                num = a["article_num"] or "?"
                titre = a["article_titre"] or ""
                head = f"### {num}"
                if titre:
                    head += f" — {titre}"
                md.append(head)
                md.append("")
                md.append(a["texte"])
                md.append("")
                meta = []
                if a["conformite_ue"]:
                    meta.append(f"*Conformité UE :* {a['conformite_ue']}")
                if a["source_inspiration"]:
                    meta.append(f"*Source inspiration :* {a['source_inspiration']}")
                if meta:
                    md.append("\n\n".join(meta))
                    md.append("")
        md.append("---")
        md.append("")

    md.append("## Notes méthodologiques")
    md.append("")
    md.append("- Posture : **flexicurité danoise** + **modèle suisse** pour la représentation, "
              "**conformité UE intégrale** (15 directives mappées, voir methodology/modeles_liberaux.md).")
    md.append("- Pipeline : 4 phases — classification Milei (3 169 sections), "
              "audit fiabilité UE-aware (8 % de faux A_SUPPRIMER détectés et corrigés), "
              "réécriture article par article (DeepSeek Flash, 3 167 appels), "
              "consolidation par titre-cible (23 appels DeepSeek).")
    md.append("- Coût total LLM : ~3 $.")
    md.append("- **À compléter** : Livre VI (Dispositions transitoires) et Titre V.2 "
              "(Articulation assurance chômage), à produire ex nihilo car non couverts par les sources.")

    out_path = OUT / "code_travail_libere.md"
    out_path.write_text("\n".join(md), encoding="utf-8")
    print(f"Écrit : {out_path}  ({out_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
