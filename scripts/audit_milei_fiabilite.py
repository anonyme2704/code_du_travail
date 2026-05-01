"""
Audit de fiabilité de la classification Milei sur le Code du travail.

Objectif : avant d'auto-supprimer 1980 sections marquées A_SUPPRIMER par Mistral Small 4
(prompt audacieux SANS contrainte UE), on échantillonne stratifié et on demande à
DeepSeek Flash si chaque section est en réalité bloquée par une directive UE.

Idem côté INDISPENSABLE : on vérifie que les 56 sections marquées indispensables
correspondent bien au noyau dur santé/sécurité (cohérence flexicurité).

Sortie : audit/audit_a_supprimer.json + audit/audit_indispensable.json + verdict console.
"""
from __future__ import annotations
import json
import random
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from pipeline.api_client import call_chat_with_fallback  # noqa: E402

DB = ROOT / "db" / "classifications.sqlite"
OUT = ROOT / "legi_travail_libere" / "audit"
OUT.mkdir(parents=True, exist_ok=True)

CODE_TRAVAIL = "LEGITEXT000006072050"
SAMPLE_SUPPRIMER = 50
SEED = 42

THEMES = {
    "contrat":     ["contrat de travail", "embauche", "rupture", "licenciement",
                    "démission", "préavis", "essai", "durée déterminée"],
    "salaire":     ["salaire", "rémunération", "paie", "smic", "minimum", "prime", "indemnité"],
    "duree":       ["durée du travail", "heures", "35 heures", "48 heures", "repos",
                    "congé", "férié", "temps partiel"],
    "sante":       ["santé", "sécurité", "amiante", "rayonnement", "travaux interdits",
                    "risque", "lieu de travail", "protection", "hygiène"],
    "represent":   ["comité", "délégué", "syndic", "représent", "élu", "délégation",
                    "cse", "instances", "social"],
    "conventions": ["convention collective", "accord collectif", "branche", "négociation"],
    "prudh":       ["prud", "litige", "juridiction", "contentieux", "conflits"],
    "autre":       [],
}


def classify_theme(path: str) -> str:
    p = (path or "").lower()
    for theme, kws in THEMES.items():
        if any(k in p for k in kws):
            return theme
    return "autre"


SYSTEM_PROMPT_SUPPRIMER = """Tu es un juriste expert en droit du travail français et en droit social européen.

Tu reçois une section du Code du travail français qui a été classée « à supprimer » par un audit antérieur \
(LLM Mistral Small 4, posture Milei audacieuse, SANS contrainte UE dans le prompt).

Ta mission : déterminer si cette section est en réalité **bloquée par au moins une directive UE** ou si elle peut être librement supprimée.

Directives UE pertinentes pour le droit du travail :
- 2003/88/CE temps de travail (48h hebdo, 11h repos quotidien, 24h hebdo, 4 sem. congés)
- 2019/1152/UE conditions transparentes et prévisibles (info écrite des conditions essentielles)
- 2000/78/CE non-discrimination (âge, handicap, orientation, religion)
- 2006/54/CE égalité H/F (salaire, charge de la preuve)
- 89/391/CEE santé-sécurité au travail (cadre)
- 92/85/CEE maternité (protection, congé)
- 94/33/CE jeunes travailleurs (travaux interdits)
- 98/59/CE licenciement collectif (info-consultation seuils 10/30j, 20/90j)
- 2001/23/CE transferts d'entreprise (maintien des contrats)
- 2002/14/CE information-consultation (cadre, seuil 50 salariés)
- 2008/94/CE insolvabilité (garantie créances salariales)
- 2022/2041/UE salaires minimaux adéquats (couverture conv. ≥ 80% si pas de SMIC légal)
- 2009/148/CE amiante (valeurs limites, surveillance)
- 2013/59/Euratom radioprotection
- 2004/37/CE cancérogènes/mutagènes/reprotoxiques

Tu réponds UNIQUEMENT en JSON valide. Pas de markdown, pas de texte avant/après."""


SYSTEM_PROMPT_INDISP = """Tu es un juriste expert en droit du travail français et en droit social européen.

Tu reçois une section du Code du travail français qui a été classée « INDISPENSABLE » par un audit antérieur (LLM Mistral Small 4, posture Milei audacieuse).

Ta mission : vérifier la cohérence de cette classification avec le projet de réécriture en flexicurité, qui retient comme noyau dur :
1. La santé et la sécurité physique du travailleur (Livre III du nouveau code)
2. Les obligations imposées explicitement par directives UE et non substituables

Tu dois dire si cette section relève vraiment du noyau dur ou si elle pourrait en réalité être déclassée en FACULTATIF (à réécrire en allégé) ou A_SUPPRIMER.

Tu réponds UNIQUEMENT en JSON valide. Pas de markdown."""


USER_TEMPLATE_SUPPRIMER = """Section :
Titre : {title}
Chemin : {path}
Justification antérieure (Milei) : {justif}

Articles :
{payload}

---

Question : cette section est-elle bloquée par au moins une directive UE de la liste système, ou peut-elle être librement supprimée par la France ?

Réponds en JSON strict, exactement ce schéma :
{{
  "verdict": "BLOQUEE_UE" | "LIBRE_SUPPRIMER",
  "directive": "ex: 2008/94/CE" ou null si LIBRE,
  "raison": "≤ 40 mots en français"
}}"""


USER_TEMPLATE_INDISP = """Section :
Titre : {title}
Chemin : {path}
Justification antérieure : {justif}

Articles :
{payload}

---

Question : cette section relève-t-elle vraiment du noyau dur (santé/sécurité physique OU contrainte UE non substituable) ou pourrait-elle être déclassée ?

Réponds en JSON strict :
{{
  "verdict": "CONFIRME_INDISPENSABLE" | "DECLASSER_FACULTATIF" | "DECLASSER_SUPPRIMER",
  "categorie_nouveau_code": "III.1" | "III.2" | "III.3" | "III.4" | "III.5" | "III.6" | "AUTRE",
  "raison": "≤ 40 mots"
}}"""


def load_rows(conn, categorie: str):
    return conn.execute(
        """
        SELECT s.section_id, s.title, s.path, s.payload_text,
               c.justification, c.confiance
        FROM classifications c
        JOIN sections s ON s.section_id = c.section_id
        WHERE c.json_ok=1 AND c.categorie=? AND s.code_id=?
        """,
        (categorie, CODE_TRAVAIL),
    ).fetchall()


def stratified_sample(rows, total: int, seed: int = SEED) -> list:
    rnd = random.Random(seed)
    by_theme: dict[str, list] = {t: [] for t in THEMES}
    for r in rows:
        by_theme[classify_theme(r["path"])].append(r)
    n_themes = len([t for t, rs in by_theme.items() if rs])
    quota = max(1, total // max(1, n_themes))
    out = []
    for theme, rs in by_theme.items():
        if not rs:
            continue
        k = min(quota, len(rs))
        out.extend(rnd.sample(rs, k))
    rnd.shuffle(out)
    return out[:total]


def audit_one(payload_max_chars: int, system: str, user_tpl: str, row, max_tokens: int = 2000):
    payload = (row["payload_text"] or "")[:payload_max_chars]
    msgs = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_tpl.format(
            title=row["title"], path=row["path"],
            justif=(row["justification"] or "")[:400],
            payload=payload,
        )},
    ]
    return call_chat_with_fallback(msgs, max_tokens=max_tokens, timeout=90)


def main():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row

    # === 1. Audit A_SUPPRIMER ===
    rows_supprimer = [r for r in load_rows(conn, "A_SUPPRIMER") if (r["confiance"] or 0) >= 70]
    print(f"A_SUPPRIMER total (conf >= 70) : {len(rows_supprimer)}")
    sample_sup = stratified_sample(rows_supprimer, SAMPLE_SUPPRIMER)
    by_theme = Counter(classify_theme(r["path"]) for r in sample_sup)
    print(f"Échantillon stratifié : {len(sample_sup)} sections — répartition : {dict(by_theme)}\n")

    results_sup = []
    t0 = time.time()
    for i, r in enumerate(sample_sup, 1):
        resp = audit_one(8000, SYSTEM_PROMPT_SUPPRIMER, USER_TEMPLATE_SUPPRIMER, r)
        p = resp.parsed or {}
        verdict = p.get("verdict", "ERREUR")
        directive = p.get("directive") or ""
        raison = (p.get("raison") or "")[:200]
        results_sup.append({
            "section_id": r["section_id"],
            "title": (r["title"] or "")[:80],
            "theme": classify_theme(r["path"]),
            "verdict": verdict,
            "directive": directive,
            "raison": raison,
            "milei_justification": (r["justification"] or "")[:200],
            "tokens_in": resp.tokens_in,
            "tokens_out": resp.tokens_out,
            "model": resp.model_used,
        })
        flag = "[!]" if verdict == "BLOQUEE_UE" else "[ok]" if verdict == "LIBRE_SUPPRIMER" else "[??]"
        print(f"[{i:>2}/{len(sample_sup)}] {flag} {verdict:<18} {(r['title'] or '')[:55]:<55} {directive}")

    dt = time.time() - t0
    bloque = sum(1 for r in results_sup if r["verdict"] == "BLOQUEE_UE")
    libre = sum(1 for r in results_sup if r["verdict"] == "LIBRE_SUPPRIMER")
    erreur = len(results_sup) - bloque - libre
    tin = sum(r["tokens_in"] for r in results_sup)
    tout = sum(r["tokens_out"] for r in results_sup)

    print()
    print("=" * 70)
    print(f"AUDIT A_SUPPRIMER — {len(results_sup)} sections en {dt:.0f}s")
    print(f"  BLOQUEE_UE       : {bloque:>3}  ({100 * bloque / len(results_sup):>4.0f}%)")
    print(f"  LIBRE_SUPPRIMER  : {libre:>3}  ({100 * libre / len(results_sup):>4.0f}%)")
    print(f"  ERREUR           : {erreur:>3}")
    print(f"  Tokens : {tin:,} in / {tout:,} out")

    taux = bloque / len(results_sup) if results_sup else 0
    print()
    if taux == 0:
        decision = "STRATEGIE A : auto-suppression directe pour les 1980 sections"
    elif taux < 0.05:
        decision = "STRATEGIE B : auto-suppression avec filtre mot-clés UE"
    elif taux < 0.15:
        decision = f"STRATEGIE C : re-classification ciblée (~{int(taux*1980)+50} sections sensibles)"
    else:
        decision = "STRATEGIE D : retraitement intégral des 1980 sections"
    print(f">>> {decision}")
    print()

    (OUT / "audit_a_supprimer.json").write_text(
        json.dumps({"sample_size": len(results_sup), "bloque": bloque, "libre": libre,
                    "erreur": erreur, "taux_bloque": taux, "decision": decision,
                    "results": results_sup}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # === 2. Audit INDISPENSABLE (toutes les 56) ===
    rows_indisp = load_rows(conn, "INDISPENSABLE")
    print(f"INDISPENSABLE total : {len(rows_indisp)} (toutes auditées)\n")

    results_ind = []
    t0 = time.time()
    for i, r in enumerate(rows_indisp, 1):
        resp = audit_one(8000, SYSTEM_PROMPT_INDISP, USER_TEMPLATE_INDISP, r)
        p = resp.parsed or {}
        verdict = p.get("verdict", "ERREUR")
        cat = p.get("categorie_nouveau_code", "")
        raison = (p.get("raison") or "")[:200]
        results_ind.append({
            "section_id": r["section_id"],
            "title": (r["title"] or "")[:80],
            "verdict": verdict,
            "categorie_nouveau_code": cat,
            "raison": raison,
            "tokens_in": resp.tokens_in,
            "tokens_out": resp.tokens_out,
        })
        flag = "[ok]" if verdict == "CONFIRME_INDISPENSABLE" else "[!]"
        print(f"[{i:>2}/{len(rows_indisp)}] {flag} {verdict:<28} -> {cat:<5} {(r['title'] or '')[:50]}")

    dt2 = time.time() - t0
    confirm = sum(1 for r in results_ind if r["verdict"] == "CONFIRME_INDISPENSABLE")
    declasse_fac = sum(1 for r in results_ind if r["verdict"] == "DECLASSER_FACULTATIF")
    declasse_sup = sum(1 for r in results_ind if r["verdict"] == "DECLASSER_SUPPRIMER")
    err2 = len(results_ind) - confirm - declasse_fac - declasse_sup

    print()
    print("=" * 70)
    print(f"AUDIT INDISPENSABLE — {len(results_ind)} sections en {dt2:.0f}s")
    print(f"  CONFIRME           : {confirm:>3}  ({100 * confirm / len(results_ind):>4.0f}%)")
    print(f"  DECLASSER_FACULT.  : {declasse_fac:>3}")
    print(f"  DECLASSER_SUPPR.   : {declasse_sup:>3}")
    print(f"  ERREUR             : {err2:>3}")

    (OUT / "audit_indispensable.json").write_text(
        json.dumps({"total": len(results_ind), "confirme": confirm,
                    "declasse_facultatif": declasse_fac,
                    "declasse_supprimer": declasse_sup, "erreur": err2,
                    "results": results_ind}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print()
    print(f"Audit complet sauvegardé dans {OUT}/")


if __name__ == "__main__":
    main()
