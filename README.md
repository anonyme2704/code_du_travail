# Code du travail libéré

> Réécriture intégrale du Code du travail français en **223 articles** (vs 45 739 actuels, soit **÷205**), version flexicurité danoise + Code des obligations suisse + conformité UE intégrale, produite par pipeline LLM.

## TL;DR

| Métrique | Valeur |
|---|---|
| **Articles produits** | **223** (sur cible 470) |
| **Compression vs ancien code** | **÷ 205** |
| Sections analysées | 3 167 sections-feuilles (45 739 articles) |
| Modèle LLM | DeepSeek Flash (`deepseek-v4-flash`) |
| Appels API total | ~3 200 |
| Tokens consommés | ~7,7 M in / 1,9 M out |
| **Coût LLM total** | **~3,2 $** |
| Durée d'exécution | ~2h30 |
| Conformité UE | 15 directives mappées article par article |

## Posture du projet

Le nouveau code combine :
- **Flexicurité danoise** pour la rupture du contrat (libre, pas de motif)
- **Code des obligations suisse** pour la concision rédactionnelle (chaque article ≤ 5 lignes)
- **Modèle suisse LParticip** pour la représentation (aucune IRP obligatoire dans la loi)
- **Modèle néo-zélandais** pour la période d'essai (90 jours)
- **Conformité UE intégrale** : 15 directives plancher non négociables

Décisions structurantes :

| Sujet | Choix |
|---|---|
| Licenciement | Libre, pas de motif sauf discrimination |
| Indemnité licenciement | 0 légale, 100 % conventionnelle |
| Période d'essai | 90 jours max |
| SMIC | Supprimé, salaire libre |
| Durée travail | 48h hebdo max (Dir UE), plus de 35h |
| Chômage | 60 % / 6 mois max + recherche/formation |
| Représentation | Activation à la demande, modèle suisse |
| Conformité UE | 15 directives intégrées sans gold-plating |

## Structure du nouveau code

| Livre | Titre | Articles | % |
|---|---|---:|---:|
| I | Contrat de travail | 25 | 11 % |
| II | Rémunération et durée du travail | 18 | 8 % |
| **III** | **Santé et sécurité au travail** | **124** | **56 %** |
| IV | Représentation collective | 30 | 13 % |
| V | Litiges, contrôle et articulation | 20 | 9 % |
| VI | Dispositions transitoires | 6 | 3 % |
| **Total** | | **223** | 100 % |

Le **Livre III santé-sécurité représente plus de la moitié du nouveau code** — confirmation que la matière non substituable est presque entièrement la sécurité physique du travailleur, conformément à la grille audacieuse Milei (les autres matières peuvent être traitées par contrat ou convention).

## Pipeline méthodologique

```
Phase 0  Décisions structurantes (humain)
   ↓
Phase 1  Benchmark des modèles libéraux étrangers (CH/DK/UK/NZ/IE)
   ↓
Phase 2  Architecture cible (~470 articles, 6 livres, 23 titres)
   ↓
Phase 2.5  Audit fiabilité de la classification Milei initiale
              (échantillon 48 sections A_SUPPRIMER + 56 INDISPENSABLE re-passées au LLM avec prompt UE-aware)
              → 8 % de faux A_SUPPRIMER détectés (sections en réalité bloquées par UE)
   ↓
Phase 3  Réécriture article par article (3 167 appels DeepSeek Flash, 4 threads, 1h44)
              → décisions : 81 % SUPPRIMER, 15 % REECRIRE, 3 % CONSERVER, 1 % FUSIONNER
   ↓
Phase 4  Consolidation par titre cible (23 + 11 appels DeepSeek)
              → fusion des 595 sections retenues en 223 articles propres
              + comblement ex nihilo des trous (V.2 chômage, Livre VI transitoire)
   ↓
Phase 5  Audit UE final + dashboard + rendu (ce repo)
```

## Contenu du repo

```
.
├── README.md                            # ce fichier
├── methodology/
│   ├── architecture_cible.md            # squelette des 6 livres (Phase 2)
│   └── modeles_liberaux.md              # benchmark CH/DK/UK/NZ/IE (Phase 1)
├── audit/
│   ├── audit_a_supprimer.json           # Phase 2.5 — 48 sections A_SUPPRIMER vérifiées UE
│   └── audit_indispensable.json         # Phase 2.5 — 56 sections INDISPENSABLE confirmées
├── output/
│   ├── code_travail_libere.md           # ⭐ LE NOUVEAU CODE (223 articles)
│   ├── code_travail_libere.pdf          # ⭐ version imprimable du nouveau code
│   ├── changements.md                   # ce qui change pour employeur/salarié/État
│   └── audit_ue_final.json              # Phase 5a — couverture UE par livre
└── scripts/
    ├── audit_milei_fiabilite.py         # Phase 2.5
    ├── rewrite_travail.py               # Phase 3
    ├── consolidate_travail.py           # Phase 4
    ├── complete_gaps.py                 # Phase 4 (V.2 + Livre VI)
    ├── export_markdown.py               # Phase 4b (rendu MD)
    ├── audit_ue_final.py                # Phase 5a
    └── build_pdf.py                     # Phase 5b (rendu PDF via xhtml2pdf)
```

Le **livrable principal** est `output/code_travail_libere.md` — c'est la nouvelle version intégrale du Code du travail, prête à lecture humaine.

## Limites et avertissements

- **Décision automatique d'un LLM** (DeepSeek Flash), pas d'un juriste humain. Les articles sont des **propositions de rédaction** issues d'une analyse documentaire automatique, pas un texte adopté ni soumis à révision constitutionnelle.
- **Toute utilisation législative effective exige une revue juridique humaine** intégrale, en particulier sur les points soulevés par l'audit UE final (manque détecté Livre IV / transferts d'entreprise, gold-plating possible sur protection des représentants syndicaux).
- **L'audit Milei initial** (sur lequel ce projet s'appuie) a été réalisé avec Mistral Small 4 sans contrainte UE dans le prompt — l'audit Phase 2.5 a corrigé 8 % de faux positifs, mais une revue plus fine reste recommandée.
- **Livre I et III audit UE final** : output trop volumineux (124 articles), à refaire en deux passes plus fines.
- **Coquille connue** : L.VI-4 fait référence au "Livre V" au lieu du "Livre IV" pour la représentation.
- **Posture politique délibérément tranchée** (flexicurité forte + chômage court). Une posture plus protectrice produirait un code différent. La grille est explicite, toute personne en désaccord peut adapter.

## Reproduire

Pré-requis :
- Snapshot LEGI de la DILA (https://echanges.dila.gouv.fr/OPENDATA/LEGI/), ~7 GB
- Le repo source [legi-milei](https://github.com/anonyme2704/legi-milei) avec sa DB SQLite de classifications
- Python 3.11+
- Clé API DeepSeek (`DEEPSEEK_API_KEY` dans `.env`)

Lancement :

```bash
# Phase 2.5 — audit fiabilité Milei
LLM_PROVIDER=deepseek_flash py -X utf8 scripts/audit_milei_fiabilite.py

# Phase 3 — réécriture
LLM_PROVIDER=deepseek_flash py -X utf8 scripts/rewrite_travail.py --threads 4 --label rewrite_travail_full_v1

# Phase 4 — consolidation
LLM_PROVIDER=deepseek_flash py -X utf8 scripts/consolidate_travail.py --threads 4
LLM_PROVIDER=deepseek_flash py -X utf8 scripts/consolidate_travail.py --titres "III.1,III.2" --max-tokens 16000
LLM_PROVIDER=deepseek_flash py -X utf8 scripts/complete_gaps.py
py -X utf8 scripts/export_markdown.py

# Phase 5a — audit UE final
LLM_PROVIDER=deepseek_flash py -X utf8 scripts/audit_ue_final.py

# Phase 5b — PDF
py -X utf8 scripts/build_pdf.py
```

## Licence

Code des scripts : MIT.
Texte du nouveau code (`output/code_travail_libere.md`) et analyses : CC-BY-4.0 — réutilisation libre avec citation.

Le **texte de l'ancien Code du travail** (LEGITEXT000006072050) n'est pas redistribué : il est public sur [legifrance.gouv.fr](https://www.legifrance.gouv.fr) ou via les snapshots DILA.

## Sources d'inspiration étrangères

- **Suisse** — Code des obligations art. 319-362a (44 articles couvrent l'essentiel du contrat de travail)
- **Danemark** — Funktionærloven + Hovedaftalen + a-kasse (modèle de flexicurité)
- **Royaume-Uni** — Employment Rights Act 1996 + Working Time Regulations 1998
- **Nouvelle-Zélande** — Employment Relations Act 2000 (90-day trial)
- **Irlande** — Industrial Relations Acts (faible codification)
- **Suisse** — Loi sur la participation 1993 (LParticip art. 3 — activation à la demande)

Voir `methodology/modeles_liberaux.md` pour le détail.
