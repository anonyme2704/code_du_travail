"""
Complète V.2 (Articulation assurance chômage) et Livre VI (Dispositions transitoires)
qui n'ont pas de source dans les rewrites — production ex nihilo basée sur le cadre
flexicurité décidé.
"""
from __future__ import annotations
import json
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from pipeline.api_client import call_chat_with_fallback, PRIMARY_MODEL, FALLBACK_MODEL  # noqa: E402
from pipeline import db  # noqa: E402

MAX_TOKENS = 6000

SYSTEM_PROMPT = """Tu es un juriste rédacteur expert en droit du travail français et droit social européen, chargé d'écrire ex nihilo certains titres du nouveau Code du travail français version flexicurité-conforme-UE.

Cadre déjà acté pour ce nouveau code :
- Licenciement libre (modèle danois), pas de motivation obligatoire sauf discrimination, indemnité 100 % conventionnelle
- Période d'essai 90 jours max
- SMIC supprimé, salaire libre par convention
- 48h hebdo max (Dir 2003/88), 11h repos, 4 sem. congés
- Représentation strict modèle suisse, aucune IRP obligatoire
- Santé-sécurité = noyau dur (Livre III, 124 articles déjà rédigés)
- Conformité UE intégrale
- ~470 articles cible total

Style :
- Chaque article : 5 lignes max, français juridique simple
- Numérotation : L.<TITRE>-1, L.<TITRE>-2, etc.
- Citer la directive UE pertinente quand applicable
- Pas de gold-plating, pas de procédure superflue

Tu réponds UNIQUEMENT en JSON valide, schéma précis donné dans la requête utilisateur."""


PROMPTS = [
    {
        "livre": "V",
        "titre": "V.2",
        "titre_label": "Articulation assurance chômage",
        "cible_articles": 5,
        "user_brief": """Rédige le **Titre V.2 — Articulation avec l'assurance chômage** du nouveau Code du travail libéré. C'est le pilier "sécurité" de la flexicurité française : il finance la sécurité du salarié pendant la recherche d'emploi, en contrepartie de la liberté totale de licenciement.

Décisions structurantes :
- **Indemnisation : 60 % du dernier salaire brut, plafond 6 mois maximum** (modèle hybride flexibilité danoise + chômage à l'américaine, choisi pour sa soutenabilité budgétaire)
- **Conditionnée à recherche active + formation obligatoire** (perte du droit en cas de refus répété de formation ou d'offre raisonnable d'emploi)
- Cotisation employeur + salarié, taux fixé annuellement par décret après consultation des partenaires sociaux
- Garantie des créances salariales en cas d'insolvabilité (équivalent AGS) — **Dir 2008/94/CE non négociable**
- Renvoi à un futur Code de l'assurance chômage et de la formation pour les modalités détaillées
- Couverture conventionnelle française ≥ 80 % satisfait Dir 2022/2041 (salaires minimaux adéquats) puisque le SMIC est supprimé : à mentionner

Cible : 5 articles, numérotés L.V.2-1 à L.V.2-5."""
    },
    {
        "livre": "VI",
        "titre": "VI",
        "titre_label": "Dispositions transitoires",
        "cible_articles": 6,
        "user_brief": """Rédige le **Livre VI — Dispositions transitoires** du nouveau Code du travail libéré.

Décisions structurantes :
- **Entrée en vigueur 18 mois après promulgation** (laisse le temps de renégocier les conventions collectives)
- **Conventions collectives existantes : maintenues 24 mois** après entrée en vigueur, puis caduques sauf renégociation explicite selon la nouvelle hiérarchie (primauté de l'accord d'entreprise sur la branche, sauf 4 thèmes verrouillés)
- **Contrats de travail en cours** : application immédiate des règles de rupture libérées dès l'entrée en vigueur (pas de droits acquis sur la rigidité du licenciement)
- **CSE et IRP existants** : maintenus jusqu'à fin du mandat en cours, puis suppression sauf demande d'un tiers des salariés (modèle suisse)
- **Abrogation expresse** de l'ancien Code du travail dans son intégralité (préciser que les textes réglementaires d'application restent en vigueur jusqu'à publication des décrets d'application)
- **Période d'observation** : un rapport annuel public au Parlement les 3 premières années pour suivre les effets sur l'emploi

Cible : 6 articles, numérotés L.VI-1 à L.VI-6."""
    },
]


def produce(prompt_def: dict) -> list[dict]:
    titre = prompt_def["titre"]
    user_msg = prompt_def["user_brief"] + f"""

Réponds en JSON strict :
{{
  "articles": [
    {{
      "article_num": "L.{titre}-1",
      "article_titre": "Titre court ≤ 50 caractères",
      "texte": "Texte de l'article, ≤ 5 lignes.",
      "conformite_ue": "Dir XXXX/YY/CE art. Z" ou null,
      "source_inspiration": "ex: DK a-kasse" ou null
    }},
    ...
  ]
}}"""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]
    resp = call_chat_with_fallback(messages, max_tokens=MAX_TOKENS, timeout=180)
    if not resp.ok or not resp.parsed:
        print(f"  ERREUR : {resp.error}")
        return []
    arts = resp.parsed.get("articles") or []
    print(f"  -> {len(arts)} articles, in={resp.tokens_in} out={resp.tokens_out}, {resp.latency_s:.1f}s")
    return arts


def main():
    db.init_db()
    run_id = db.start_run(
        label="consolidate_travail_v1",
        primary_model=PRIMARY_MODEL, fallback_model=FALLBACK_MODEL,
        grid_version="consolidate-v1", prompt_version="gaps-v1.0",
        notes="Comblement V.2 (chômage) et Livre VI (transitoire)",
    )
    print(f"Run #{run_id} démarré.\n")

    for pd in PROMPTS:
        print(f"=== Livre {pd['livre']} / Titre {pd['titre']} — {pd['titre_label']} ===")
        arts = produce(pd)
        with db.connect() as c:
            for a in arts:
                if not isinstance(a, dict) or not a.get("texte"):
                    continue
                c.execute(
                    "INSERT INTO consolidated_articles(run_id, livre_cible, titre_cible, "
                    "article_num, article_titre, texte, conformite_ue, source_inspiration, "
                    "source_sections_json, timestamp) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (run_id, pd["livre"], pd["titre"],
                     a.get("article_num") or f"L.{pd['titre']}-?",
                     a.get("article_titre") or "",
                     a["texte"],
                     a.get("conformite_ue") or "",
                     a.get("source_inspiration") or "",
                     "[]",
                     time.time()),
                )
        print()

    db.end_run(run_id)
    n = sqlite3.connect(db.DB_PATH).execute(
        "SELECT COUNT(*) FROM consolidated_articles WHERE run_id=?", (run_id,)
    ).fetchone()[0]
    print(f"Total articles ajoutés : {n}")


if __name__ == "__main__":
    main()
