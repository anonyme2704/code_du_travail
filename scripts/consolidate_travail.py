"""
Phase 4 — Consolidation des 602 réécritures vers les ~470 articles cibles du nouveau Code.

Pour chaque titre-cible (I.1, I.2, ..., V.3, ~26 au total), on regroupe toutes les
sections sources mappées et on demande à DeepSeek Flash de produire la liste consolidée
des articles cibles cohérents (déduplication, fusion, renumérotation).

Output :
  - table consolidated_articles dans db/classifications.sqlite
  - legi_travail_libere/output/code_travail_libere.md (lecture humaine)
"""
from __future__ import annotations
import argparse
import json
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from pipeline.api_client import call_chat_with_fallback, PRIMARY_MODEL, FALLBACK_MODEL, PROVIDER  # noqa: E402
from pipeline import db  # noqa: E402

CODE_TRAVAIL = "LEGITEXT000006072050"
GRID_VERSION = "consolidate-v1"
PROMPT_VERSION = "consolidate-v1.0"
MAX_TOKENS = 8000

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
    "IV.6": "Dispositions diverses représentation",
    "IV.7": "Dispositions diverses représentation",
    "V.1": "Conseil de prud'hommes",
    "V.2": "Articulation assurance chômage",
    "V.3": "Sanctions",
}


SYSTEM_PROMPT = """Tu es un juriste rédacteur expert en droit du travail français et droit social européen, chargé de consolider en articles de loi propres et concis les réécritures préparatoires d'un nouveau Code du travail français version flexicurité-conforme-UE.

Cadre déjà acté :
- Licenciement libre (modèle danois), pas de motivation obligatoire sauf discrimination, indemnité 100 % conventionnelle
- Période d'essai 90 jours max
- SMIC supprimé, salaire libre par convention
- 48h hebdo max (Dir 2003/88), 11h repos, 4 sem. congés, plus de 35h
- Chômage 60 % / 6 mois max
- Représentation strictement modèle suisse, aucune IRP obligatoire dans la loi, seuil 50 = strict minimum UE Dir 2002/14, zéro gold-plating
- Santé-sécurité = noyau dur (Livre III), respect intégral des directives UE santé-sécurité

Tu reçois en input toutes les réécritures préparatoires mappées vers UN MÊME titre-cible du nouveau code. Ta mission : produire la **liste finale et propre des articles** de ce titre, en :
1. Fusionnant les redondances (plusieurs sections sources peuvent traiter la même idée → un seul article)
2. Numérotant proprement (L.<TITRE>-1, L.<TITRE>-2, etc., ex: L.I.4-1)
3. Préservant TOUTES les obligations imposées par directives UE (vérifier directive par directive, ne rien perdre)
4. Respectant la cible : ≤ 5 lignes par article, français juridique simple, pas de gold-plating
5. Ordonnant logiquement : principes d'abord, puis modalités, puis sanctions, puis dérogations

Tu réponds UNIQUEMENT en JSON valide, schéma précis ci-dessous."""


USER_TEMPLATE = """Titre-cible à consolider : **{livre_label} > {titre} — {titre_label}**

Tu disposes de {n_sources} sections-sources réécrites mappées vers ce titre. Voici leur contenu :

{sources_block}

---

Mission : produire la liste finale des articles de ce titre dans le nouveau Code du travail libéré.

Exigences :
- Vise **{cible_articles} articles** environ pour ce titre (peut varier de ±50 % selon la matière). Le nouveau code total vise ~470 articles, dont :
  * Livre I (contrat) ~80 — Livre II (rémunération/durée) ~60 — Livre III (santé-sécurité) ~200 — Livre IV (représentation) ~50 — Livre V (litiges) ~50
- Chaque article : **5 lignes maximum**, français juridique, principe d'abord
- Numérotation : "L.{titre}-1", "L.{titre}-2", ...
- Préserve TOUTES les obligations UE des sources (cite la directive dans conformite_ue)
- Si plusieurs sources sont redondantes : un seul article
- Si la matière est principalement procédurale et substituable : peu d'articles voire zéro
- Pas de gold-plating : si la directive dit "informer", écris "informer"

Réponds en JSON strict :
{{
  "articles": [
    {{
      "article_num": "L.{titre}-1",
      "article_titre": "Titre court ≤ 50 caractères",
      "texte": "Texte de l'article, ≤ 5 lignes. Une obligation par alinéa.",
      "conformite_ue": "Dir XXXX/YY/CE art. Z" ou null,
      "source_inspiration": "ex: CH CO 335 ; DK Funktionærloven §2" ou null,
      "source_sections": ["LEGISCTA00...", ...]
    }},
    ...
  ],
  "commentaire_consolidation": "≤ 50 mots — quel choix d'articulation a été fait, qu'est-ce qui a été abandonné comme redondant"
}}

Réponds UNIQUEMENT le JSON, pas de texte avant ou après."""


def cible_articles_for(livre: str, titre: str, n_sources: int) -> int:
    """Heuristique : nombre d'articles cibles à viser pour ce titre."""
    base = {
        "I": 80, "II": 60, "III": 200, "IV": 50, "V": 50, "VI": 30,
    }.get(livre, 30)
    n_titres = {"I": 5, "II": 3, "III": 6, "IV": 5, "V": 3, "VI": 4}.get(livre, 4)
    target = base // n_titres
    if n_sources < target:
        target = max(3, n_sources)
    return target


def build_sources_block(rows) -> str:
    parts = []
    for r in rows:
        snippet = []
        snippet.append(f"[Source {r['section_id']}] décision={r['decision']}")
        if r["texte_reformule"]:
            snippet.append(f"  Texte préparatoire : {r['texte_reformule']}")
        if r["conformite_ue"]:
            snippet.append(f"  Conformité UE : {r['conformite_ue']}")
        if r["source_inspiration"]:
            snippet.append(f"  Inspiration : {r['source_inspiration']}")
        if r["justification"]:
            snippet.append(f"  Justification : {r['justification'][:200]}")
        parts.append("\n".join(snippet))
    return "\n\n".join(parts)


def consolidate_one(run_id: int, src_run_id: int, livre: str, titre: str) -> tuple[bool, str]:
    """Consolide tous les rewrites d'un titre cible en articles finaux.
    Ouvre sa propre connexion SQLite (thread-safe)."""
    local = sqlite3.connect(db.DB_PATH)
    local.row_factory = sqlite3.Row
    rows = local.execute(
        """
        SELECT section_id, decision, texte_reformule, conformite_ue,
               source_inspiration, justification
        FROM rewrites
        WHERE run_id=? AND json_ok=1 AND livre_cible=? AND titre_cible=?
              AND decision IN ('REECRIRE','CONSERVER','FUSIONNER')
        ORDER BY section_id
        """,
        (src_run_id, livre, titre),
    ).fetchall()
    local.close()
    if not rows:
        return False, "aucune source"

    n = len(rows)
    cible = cible_articles_for(livre, titre, n)
    sources_block = build_sources_block(rows)
    titre_label = TITRE_LABELS.get(titre, titre)
    livre_label = LIVRE_LABELS.get(livre, livre)
    user_prompt = USER_TEMPLATE.format(
        livre_label=f"Livre {livre} ({livre_label})",
        titre=titre, titre_label=titre_label,
        n_sources=n, cible_articles=cible,
        sources_block=sources_block,
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]
    resp = call_chat_with_fallback(messages, max_tokens=MAX_TOKENS, timeout=240)
    if not resp.ok or not resp.parsed:
        return False, f"API/JSON: {resp.error or 'parse'}"

    articles = resp.parsed.get("articles") or []
    if not isinstance(articles, list):
        return False, "format articles invalide"

    n_inserted = 0
    with db.connect() as c:
        for a in articles:
            if not isinstance(a, dict) or not a.get("texte"):
                continue
            srcs = a.get("source_sections") or []
            c.execute(
                "INSERT INTO consolidated_articles(run_id, livre_cible, titre_cible, "
                "article_num, article_titre, texte, conformite_ue, source_inspiration, "
                "source_sections_json, timestamp) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (run_id, livre, titre,
                 a.get("article_num") or f"L.{titre}-?",
                 a.get("article_titre") or "",
                 a["texte"],
                 a.get("conformite_ue") or "",
                 a.get("source_inspiration") or "",
                 json.dumps(srcs, ensure_ascii=False),
                 time.time()),
            )
            n_inserted += 1
    return True, f"{n_inserted} articles produits ({n} sources -> {n_inserted}, in={resp.tokens_in}, out={resp.tokens_out}, {resp.latency_s:.1f}s)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src-run", type=int, default=0,
                    help="run_id source des rewrites (0 = dernier rewrite_travail_full_v1)")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--titres", default="",
                    help="Liste de titres à traiter, séparés par virgule (ex: III.1,III.2). Vide = tous.")
    ap.add_argument("--max-tokens", type=int, default=0,
                    help="Override max_tokens (0 = défaut MAX_TOKENS).")
    args = ap.parse_args()
    if args.max_tokens:
        global MAX_TOKENS
        MAX_TOKENS = args.max_tokens
        print(f"max_tokens override = {MAX_TOKENS}")

    conn = sqlite3.connect(db.DB_PATH)
    conn.row_factory = sqlite3.Row

    src_run = args.src_run
    if not src_run:
        src_run = conn.execute(
            "SELECT MAX(run_id) FROM runs WHERE label='rewrite_travail_full_v1'"
        ).fetchone()[0]
    print(f"Source rewrites : run #{src_run}")

    titres = conn.execute(
        """
        SELECT livre_cible, titre_cible, COUNT(*) AS n
        FROM rewrites
        WHERE run_id=? AND json_ok=1 AND decision IN ('REECRIRE','CONSERVER','FUSIONNER')
              AND livre_cible IN ('I','II','III','IV','V','VI')
              AND titre_cible IS NOT NULL
        GROUP BY livre_cible, titre_cible
        ORDER BY livre_cible, titre_cible
        """, (src_run,),
    ).fetchall()
    if args.titres:
        keep = {t.strip() for t in args.titres.split(",") if t.strip()}
        titres = [t for t in titres if t["titre_cible"] in keep]
        print(f"Filtre titres : {keep} -> {len(titres)} matchant")
    print(f"Titres-cibles à consolider : {len(titres)}")
    for t in titres:
        print(f"  {t['livre_cible']}/{t['titre_cible']:<8} ({t['n']:>3} sources)")

    db.init_db()
    run_id = db.start_run(
        label="consolidate_travail_v1",
        primary_model=PRIMARY_MODEL, fallback_model=FALLBACK_MODEL,
        grid_version=GRID_VERSION, prompt_version=PROMPT_VERSION,
        notes=f"Consolidation Code du travail libéré depuis rewrites run #{src_run}",
    )
    print(f"\nRun consolidation #{run_id} démarré.\n")

    print_lock = threading.Lock()
    counter = {"done": 0}
    t0 = time.time()

    def worker(t):
        livre, titre = t["livre_cible"], t["titre_cible"]
        try:
            ok, msg = consolidate_one(run_id, src_run, livre, titre)
        except Exception as e:
            ok, msg = False, f"exception: {type(e).__name__}: {e}"
        with print_lock:
            counter["done"] += 1
            d = counter["done"]
            flag = "OK " if ok else "ERR"
            print(f"[{d:>2}/{len(titres)}] {flag} {livre}/{titre:<8} -> {msg}", flush=True)
        return ok

    if args.threads <= 1:
        for t in titres:
            worker(t)
    else:
        with ThreadPoolExecutor(max_workers=args.threads) as ex:
            futs = [ex.submit(worker, t) for t in titres]
            for f in as_completed(futs):
                f.result()

    dt = time.time() - t0
    db.end_run(run_id)

    n_arts = conn.execute(
        "SELECT COUNT(*) FROM consolidated_articles WHERE run_id=?", (run_id,)
    ).fetchone()[0]
    by_livre = conn.execute(
        "SELECT livre_cible, COUNT(*) AS n FROM consolidated_articles WHERE run_id=? "
        "GROUP BY livre_cible ORDER BY livre_cible", (run_id,),
    ).fetchall()

    print()
    print("=" * 70)
    print(f"Consolidation terminée en {dt:.0f}s")
    print(f"  Articles produits : {n_arts}")
    for r in by_livre:
        print(f"    Livre {r['livre_cible']:<5} : {r['n']:>3} articles")
    print(f"\nRun id : {run_id}")


if __name__ == "__main__":
    main()
