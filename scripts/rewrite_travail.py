"""
Pipeline de réécriture du Code du travail français vers la version flexicurité-conforme-UE.

Pour chaque section feuille du Code du travail (3169 sections, déjà extraites en DB par
le pipeline Milei), DeepSeek Flash :
  1. Audite la conformité UE de la section (8 % de faux A_SUPPRIMER détectés en Phase 2.5)
  2. Décide : SUPPRIMER | FUSIONNER | REECRIRE | CONSERVER
  3. Si REECRIRE/CONSERVER : produit le texte reformulé (≤ 5 lignes), avec mapping vers
     un Livre/Titre/Article du nouveau code, citation de la directive UE et de la source
     étrangère d'inspiration

Persistance : table `rewrites` de db/classifications.sqlite.
"""
from __future__ import annotations
import argparse
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from pipeline.api_client import (  # noqa: E402
    call_chat_with_fallback, PRIMARY_MODEL, FALLBACK_MODEL, PROVIDER,
)
from pipeline import db  # noqa: E402

CODE_TRAVAIL = "LEGITEXT000006072050"
GRID_VERSION = "flexicurite-v1"
PROMPT_VERSION = "rewrite-v1.0"
MAX_TOKENS = 4096 if PROVIDER.startswith("deepseek") else 1500

SYSTEM_PROMPT = """Tu es un juriste expert en droit du travail français et en droit social européen, chargé de réécrire le Code du travail français en une version radicalement allégée, inspirée de la flexicurité danoise et du Code des obligations suisse, **strictement conforme au droit de l'Union européenne**.

CADRE DE LA RÉÉCRITURE — décisions structurantes déjà prises :

1. LICENCIEMENT LIBRE (modèle danois). Pas de motivation obligatoire sauf discrimination. Préavis selon ancienneté (1-6 mois). AUCUNE indemnité légale — entièrement renvoyée aux conventions collectives.
2. PÉRIODE D'ESSAI plafonnée 90 jours (modèle Nouvelle-Zélande). Logique : la rupture étant libre, l'essai long n'a pas de raison d'être.
3. SMIC SUPPRIMÉ. Salaire libre, négociation par branche/entreprise (couverture conventionnelle FR ~98 % satisfait Dir 2022/2041).
4. DURÉE DU TRAVAIL : plafond 48h hebdo (Dir 2003/88), 11h repos quotidien, 24h hebdo, 4 sem. congés. PAS de 35h. Salaire et heures librement négociés sous plafond UE.
5. INDEMNISATION CHÔMAGE : 60 % du salaire / 6 mois max, conditionnée recherche+formation. Renvoi à un Code de l'assurance chômage à part.
6. REPRÉSENTATION : modèle suisse strict avec activation à la demande (LParticip art. 3). AUCUNE IRP obligatoire dans la loi. Le seuil 50 salariés est conservé uniquement parce que la Dir 2002/14 l'impose, mais STRICT MINIMUM UE — aucun gold-plating français. Plus de CSE, plus de BDESE, plus de règlement intérieur obligatoire.
7. SANTÉ-SÉCURITÉ : noyau dur préservé (Livre III ~200 articles). Toutes les directives UE santé-sécurité sont incompressibles.

CIBLE — 6 livres, ~470 articles total :
- Livre I (Contrat de travail, ~80 art.) : I.1 Formation / I.2 Exécution / I.3 Suspension / I.4 Rupture
- Livre II (Rémunération et durée, ~60 art.) : II.1 Rémunération / II.2 Durée / II.3 Congés
- Livre III (Santé-sécurité, ~200 art.) : III.1 Obligations générales / III.2 Risques spécifiques (amiante, rayonnements, CMR) / III.3 Lieux de travail / III.4 Inspection / III.5 Droit de retrait / III.6 Travailleurs vulnérables
- Livre IV (Représentation, ~50 art.) : IV.1 Conventions collectives / IV.2 Représentation à la demande / IV.3 Syndicats / IV.4 Grève / IV.5 Information-consultation (planchers UE seulement)
- Livre V (Litiges, ~50 art.) : V.1 Prud'hommes (médiation, barémisation) / V.2 Articulation chômage / V.3 Sanctions
- Livre VI (Transitoire, ~30 art.)

DIRECTIVES UE INFRANCHISSABLES :
- 2003/88 temps de travail
- 2019/1152 conditions transparentes
- 2000/78 non-discrimination
- 2006/54 égalité H/F
- 89/391 santé-sécurité cadre
- 92/85 maternité
- 94/33 jeunes
- 98/59 licenciement collectif
- 2001/23 transferts
- 2002/14 information-consultation
- 2008/94 insolvabilité
- 2022/2041 salaires minimaux
- 2009/148 amiante
- 2013/59 radioprotection
- 2004/37 cancérogènes
- 2001/86 implication travailleurs SE

POSTURE GÉNÉRALE :
- Présomption de superflu : une disposition est supprimée sauf si elle est (a) santé-sécurité, (b) imposée par directive UE non substituable, ou (c) un principe contractuel essentiel.
- Renvoi systématique au contrat ou à la convention collective pour le détail.
- Chaque article cible : ≤ 5 lignes, en français juridique simple.
- Pas de gold-plating : si la directive UE dit "informer", on écrit "informer" — pas une procédure française à 12 étapes.

Tu réponds UNIQUEMENT en JSON valide. Pas de markdown, pas de texte avant/après."""


USER_TEMPLATE = """Section du Code du travail français à traiter :

Titre : {title}
Chemin : {path}
Identifiant : {section_id}
Nombre d'articles : {nb_articles}
Classification antérieure (Milei) : {milei_categorie} (confiance {milei_conf})
Justification antérieure : {milei_justif}

Articles :

{payload}

---

Tâche : à la lumière du cadre flexicurité-UE défini en system, prends UNE décision unique pour cette section.

DECISION possible :
- "SUPPRIMER" : la section disparaît du nouveau code, aucune réécriture. À utiliser si elle n'apporte rien que le contrat/convention/UE ne couvre déjà ailleurs.
- "FUSIONNER" : la matière est conservée mais intégrée à un autre article cible déjà prévu. Pas de nouvel article créé.
- "REECRIRE" : la matière mérite un article propre dans le nouveau code, en version allégée.
- "CONSERVER" : la disposition est si bien rédigée et précise (typiquement santé-sécurité technique) qu'on la reprend quasiment à l'identique.

ATTENTION — vérifie SYSTÉMATIQUEMENT la conformité UE avant de décider SUPPRIMER. Si une directive UE impose une obligation que la section porte, la décision DOIT être REECRIRE ou CONSERVER (pas SUPPRIMER), et conformite_ue doit citer la directive.

Réponds en JSON strict, UN SEUL objet, exactement ce schéma :
{{
  "decision": "SUPPRIMER" | "FUSIONNER" | "REECRIRE" | "CONSERVER",
  "livre_cible": "I" | "II" | "III" | "IV" | "V" | "VI" | null,
  "titre_cible": "I.4" | "II.2" | "III.1" | etc. | null,
  "article_cible": "L.I-12" (libre, mnémonique) | null,
  "texte_reformule": "≤ 5 lignes, en français juridique simple — UNIQUEMENT si decision=REECRIRE ou CONSERVER, sinon null",
  "conformite_ue": "ex: Dir 2003/88/CE art. 6" ou null si la section n'est pas concernée par une directive UE,
  "source_inspiration": "ex: CH CO 335" ou null,
  "justification": "≤ 60 mots en français, expliquant brièvement la décision"
}}"""


def build_user_prompt(row: dict, milei: dict) -> str:
    payload = (row["payload_text"] or "")[:9000]
    return USER_TEMPLATE.format(
        title=row["title"], path=row["path"], section_id=row["section_id"],
        nb_articles=row["nb_articles"], payload=payload,
        milei_categorie=milei.get("categorie", "?"),
        milei_conf=milei.get("confiance", "?"),
        milei_justif=(milei.get("justification") or "")[:500],
    )


def load_sections_to_rewrite(conn, exclude_indispensable: bool = True) -> list[dict]:
    """Charge toutes les sections du Code du travail avec leur classif Milei.
    Par défaut, exclut les 56 INDISPENSABLE (déjà mappées par l'audit Phase 2.5)."""
    rows = conn.execute(
        """
        SELECT s.section_id, s.title, s.path, s.payload_text, s.nb_articles,
               c.categorie, c.confiance, c.justification
        FROM sections s
        JOIN classifications c ON c.section_id = s.section_id
        WHERE s.code_id = ? AND c.json_ok = 1
        ORDER BY s.section_id
        """,
        (CODE_TRAVAIL,),
    ).fetchall()
    out = []
    for r in rows:
        if exclude_indispensable and r["categorie"] == "INDISPENSABLE":
            continue
        out.append({k: r[k] for k in r.keys()})
    return out


def import_indispensable_from_audit(run_id: int):
    """Charge les 54 sections INDISPENSABLE confirmées par l'audit Phase 2.5 directement
    en table rewrites avec decision=CONSERVER, livre III. Pas d'appel API."""
    import json as _json
    audit_file = ROOT / "legi_travail_libere" / "audit" / "audit_indispensable.json"
    if not audit_file.exists():
        print(f"  ! Pas d'audit indispensable trouvé à {audit_file}")
        return 0
    audit = _json.loads(audit_file.read_text(encoding="utf-8"))
    n = 0
    for r in audit["results"]:
        if r["verdict"] != "CONFIRME_INDISPENSABLE":
            continue
        cat = r.get("categorie_nouveau_code") or "AUTRE"
        livre = "III" if cat.startswith("III") else "AUTRE"
        titre = cat if cat.startswith("III") else None
        parsed = {
            "decision": "CONSERVER",
            "livre_cible": livre,
            "titre_cible": titre,
            "article_cible": None,
            "texte_reformule": None,
            "conformite_ue": "Dir 89/391/CEE et dérivées (santé-sécurité)",
            "source_inspiration": "noyau dur préservé",
            "justification": (r.get("raison") or "")[:300],
        }
        db.insert_rewrite(
            run_id=run_id, section_id=r["section_id"], model_used="audit_phase_2.5",
            parsed=parsed, raw="audit", tokens_in=0, tokens_out=0,
            latency=0.0, error=None,
            prompt_hash="audit_phase_2_5_indispensable",
        )
        n += 1
    return n


def process_section(run_id: int, row: dict) -> tuple[bool, str]:
    sid = row["section_id"]
    if db.already_rewritten(run_id, sid):
        return True, "déjà réécrit (skip)"

    milei = {
        "categorie": row.get("categorie"),
        "confiance": row.get("confiance"),
        "justification": row.get("justification"),
    }
    user_prompt = build_user_prompt(row, milei)
    prompt_hash = db.hash_text(SYSTEM_PROMPT + "\n---\n" + user_prompt)

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]
    resp = call_chat_with_fallback(messages, max_tokens=MAX_TOKENS, timeout=180)
    db.insert_rewrite(
        run_id=run_id, section_id=sid, model_used=resp.model_used,
        parsed=resp.parsed, raw=resp.raw_content,
        tokens_in=resp.tokens_in, tokens_out=resp.tokens_out,
        latency=resp.latency_s, error=resp.error, prompt_hash=prompt_hash,
    )
    if not resp.ok:
        return False, f"API: {resp.error}"
    if not resp.parsed:
        return False, "JSON invalide"
    dec = resp.parsed.get("decision")
    livre = resp.parsed.get("livre_cible") or "-"
    titre = resp.parsed.get("titre_cible") or "-"
    return True, f"{dec:<10} -> {livre}/{titre} ({resp.tokens_in}+{resp.tokens_out}t, {resp.latency_s:.1f}s)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0,
                    help="Limite nombre de sections (0 = toutes). Test : --limit 10")
    ap.add_argument("--resume", type=int, default=0,
                    help="Reprendre un run_id existant")
    ap.add_argument("--label", default="rewrite_travail_v1")
    ap.add_argument("--threads", type=int, default=1,
                    help="Nombre de threads parallèles (rate limiter partagé).")
    args = ap.parse_args()

    conn = sqlite3.connect(db.DB_PATH)
    conn.row_factory = sqlite3.Row
    sections = load_sections_to_rewrite(conn, exclude_indispensable=True)

    if args.limit:
        # Échantillon stratifié pour le test : mix des 3 catégories Milei
        from collections import defaultdict
        import random
        rnd = random.Random(42)
        by_cat = defaultdict(list)
        for s in sections:
            by_cat[s["categorie"]].append(s)
        per = max(1, args.limit // len(by_cat))
        sample = []
        for cat, lst in by_cat.items():
            sample.extend(rnd.sample(lst, min(per, len(lst))))
        rnd.shuffle(sample)
        sections = sample[:args.limit]

    print(f"Sections à réécrire : {len(sections)}")

    if args.resume:
        run_id = args.resume
        print(f"Reprise run #{run_id}")
    else:
        db.init_db()
        run_id = db.start_run(
            label=args.label, primary_model=PRIMARY_MODEL, fallback_model=FALLBACK_MODEL,
            grid_version=GRID_VERSION, prompt_version=PROMPT_VERSION,
            notes=f"Réécriture Code du travail flexicurité-UE ({PRIMARY_MODEL}, limit={args.limit or 'all'})",
        )
        print(f"Run #{run_id} démarré.")

        # Importer les INDISPENSABLE depuis l'audit (sans appel API) au début du run complet
        if not args.limit:
            n_imp = import_indispensable_from_audit(run_id)
            print(f"  Importé {n_imp} sections INDISPENSABLE depuis l'audit Phase 2.5")

    print()
    t0 = time.time()
    print_lock = threading.Lock()
    counter = {"done": 0}

    def worker(idx_row):
        idx, row = idx_row
        try:
            ok, msg = process_section(run_id, row)
        except Exception as e:
            ok, msg = False, f"exception: {type(e).__name__}: {e}"
        with print_lock:
            counter["done"] += 1
            done = counter["done"]
            flag = "OK " if ok else "ERR"
            title = (row['title'] or '').replace('&#13;', ' ').strip()[:55]
            cat = (row.get('categorie') or '?')[:12]
            print(f"[{done:>4}/{len(sections)}] {flag} {cat:<12} {row['section_id']} {title:<55} -> {msg}", flush=True)
            if done % 100 == 0:
                elapsed = time.time() - t0
                rate = done / elapsed if elapsed > 0 else 0
                eta = (len(sections) - done) / rate if rate > 0 else 0
                print(f"  --- checkpoint {done}/{len(sections)} ({elapsed/60:.1f} min, ~{eta/60:.0f} min restantes) ---", flush=True)
        return ok

    if args.threads <= 1:
        for x in enumerate(sections, 1):
            worker(x)
    else:
        with ThreadPoolExecutor(max_workers=args.threads) as ex:
            futs = [ex.submit(worker, x) for x in enumerate(sections, 1)]
            for f in as_completed(futs):
                f.result()

    dt = time.time() - t0
    db.end_run(run_id)
    s = db.rewrite_summary(run_id)
    print()
    print("=" * 70)
    print(f"Run #{run_id} terminé en {dt:.0f}s ({dt/60:.1f} min)")
    print(f"  Total : {s['total']}  ok={s['ok']}  err={s['total']-s['ok']}")
    print(f"  Tokens : in={s['tokens_in']:,}  out={s['tokens_out']:,}")
    print(f"  Latence moy : {s['avg_latency']:.1f}s")
    print(f"  Décisions : {s['decisions']}")
    print(f"  Livres    : {s['livres']}")


if __name__ == "__main__":
    main()
