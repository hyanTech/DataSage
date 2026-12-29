# DataSage — Analyste de données IA (text-to-SQL)

Pipeline qui **importe automatiquement des données publiques**, les **nettoie** et les stocke dans PostgreSQL, puis un **agent IA** qui répond aux questions en langage naturel : il **génère une requête SQL, la vérifie, l'exécute** et affiche la réponse avec un **tableau et un graphique**.
Sa fiabilité est **mesurée** : un jeu de questions de test donne un score automatique.

> Objectif du projet : démontrer un pipeline de données propre et une IA **encadrée et vérifiable** (le SQL n'est jamais exécuté sans contrôle).

> **État : week-end 2 terminé.** L'import automatique, l'agent et l'API fonctionnent ; l'interface et l'évaluation ne sont pas encore écrites. Ce README reste le cahier des charges. Avancement dans la [section 11](#11-plan-de-réalisation-week-ends).

---

## 1. Données utilisées

**[Prix des carburants en France – Flux instantané v2](https://data.economie.gouv.fr/explore/dataset/prix-des-carburants-en-france-flux-instantane-v2)** (DGCCRF, mis à jour en continu, [Licence Ouverte v2.0](https://www.etalab.gouv.fr/wp-content/uploads/2017/04/ETALAB-Licence-Ouverte-v2.0.pdf)) : environ 9 800 stations, avec adresses, coordonnées, carburants, prix, dates de mise à jour. Aucune clé n'est nécessaire.
- Source et licence indiquées dans `data/SOURCES.md`.
- Le code d'import doit rester générique (une classe `Source` par jeu de données) pour pouvoir ajouter une autre source plus tard.
- Une ligne par station, un couple de colonnes par carburant (`gazole_prix`, `gazole_maj`, etc.) : à transformer en une ligne par station et par carburant.
- Coordonnées à lire dans `geom` : `latitude` et `longitude` sont du texte, multipliées par 100 000.
- Dates à corriger : le flux les annonce en UTC (`+00:00`), mais donne l'heure de Paris.
- Le flux donne les prix **actuels** : l'historique se construit au fil des imports. Une question sur « les 7 derniers jours » n'a donc de réponse complète qu'après 7 jours d'imports.

Exemples de questions :
- « Quelle est la station la moins chère pour le gazole à Versailles ? »
- « Prix moyen du SP98 par département en Île-de-France. »
- « Comment a évolué le prix moyen du gazole sur les 7 derniers jours ? »

## 2. Fonctionnalités (MVP)

1. **Import automatique (ETL)**
   - téléchargement du flux public, lecture et transformation avec **pandas** ;
   - **nettoyage et validation** : types, prix aberrants (≤ 0 ou hors plage), doublons, coordonnées invalides, valeurs manquantes ;
   - **chargement idempotent** (upsert) : relancer l'import ne crée pas de doublons ;
   - **historisation** des prix pour pouvoir analyser l'évolution ;
   - **rapport de qualité** à chaque import (lignes lues, chargées, rejetées et motif) ;
   - planification : import toutes les heures (service `scheduler` dans Docker Compose).
2. **Agent text-to-SQL**
   - l'agent reçoit la question + le **schéma décrit** des tables (colonnes, types, exemples de valeurs) ;
   - il génère une requête SQL **PostgreSQL** ;
   - la requête passe par un **validateur** (section 5) avant toute exécution ;
   - en cas d'erreur SQL, **une seule** tentative de correction avec le message d'erreur ;
   - réponse finale : phrase courte + tableau + type de graphique proposé (barres, ligne, aucun).
3. **Refus contrôlé** : question hors sujet, données absentes, ou demande de modification → « Je ne peux pas répondre à cette question avec les données disponibles ».
4. **Transparence** : la requête SQL exécutée est affichée sous la réponse.
5. **Évaluation automatique** : jeu de questions de test + script de score.
6. **Interface web** : champ de question, réponse, tableau, graphique, SQL dépliable, état du dernier import.
7. **Journalisation** : question, SQL généré, validation, nombre de lignes, temps de réponse, coût estimé.

## 3. Stack technique

- **Python 3.12**, **FastAPI**, **Pydantic**
- **pandas** (transformation et nettoyage), **httpx** (téléchargement)
- **PostgreSQL 16** ; **SQLAlchemy** ; migrations **Alembic**
- **sqlglot** (analyse et validation du SQL généré)
- **LLM** : même couche d'abstraction que DocuSure (`LLMProvider`) : **Groq**, **Mistral** ou **OpenAI**, choisi dans `.env`
- **APScheduler** (planification des imports)
- **Front-end** : **Vue 3 + Vite + TypeScript**, Tailwind CSS, **Chart.js**
- **Qualité** : pytest, Vitest, Ruff ; **CI** GitHub Actions
- **Dépendances** : **uv** (Python) et **npm** (front-end), comme DocuSure
- **Docker Compose** : `db`, `api`, `scheduler`, `web`

## 4. Structure attendue

```
DataSage/
├── .github/workflows/ci.yml     # tests et lint à chaque push
├── api/
│   ├── Dockerfile
│   ├── pyproject.toml           # dépendances Python (uv)
│   ├── alembic.ini
│   ├── app/
│   │   ├── main.py              # routes FastAPI
│   │   ├── config.py
│   │   ├── etl/
│   │   │   ├── sources.py       # classe Source + source carburants
│   │   │   ├── extract.py
│   │   │   ├── transform.py     # nettoyage, validation
│   │   │   ├── load.py          # upsert + historique
│   │   │   ├── quality.py       # rapport de qualité
│   │   │   └── run.py           # lance un import complet (python -m app.etl.run)
│   │   ├── agent/
│   │   │   ├── schema_context.py  # description du schéma pour le LLM
│   │   │   ├── sql_generator.py
│   │   │   ├── sql_validator.py   # règles de sécurité (sqlglot)
│   │   │   ├── executor.py        # exécution en lecture seule
│   │   │   ├── answer.py          # phrase + tableau + type de graphique
│   │   │   └── pipeline.py        # enchaîne les étapes et journalise
│   │   ├── llm/                 # base.py, groq.py, mistral.py, openai.py
│   │   ├── db.py
│   │   ├── models.py            # tables (SQLAlchemy)
│   │   └── logging_store.py
│   ├── scheduler.py             # imports planifiés
│   ├── migrations/              # Alembic
│   ├── eval/
│   │   ├── fixtures/            # petit jeu de données figé
│   │   ├── questions.jsonl
│   │   ├── results.md           # scores produits par run_eval.py
│   │   └── run_eval.py
│   └── tests/
├── web/                         # interface Vue 3
├── data/SOURCES.md
├── docker-compose.yml
├── .env.example
└── README.md
```

### Tables

| Table | Contenu |
|---|---|
| `stations` | une ligne par station : adresse, ville, département, région, coordonnées, autoroute ou non, présente ou non dans le dernier import |
| `current_prices` | prix en vigueur au dernier import : une ligne par station et par carburant |
| `price_history` | tous les prix observés : une ligne par changement déclaré |
| `daily_prices` | vue : prix en vigueur à la fin de chaque jour depuis le premier import, reconstitués à partir des changements |
| `etl_runs` | journal des imports : statut, dates, rapport de qualité, erreur |
| `question_logs` | journal des questions : requêtes proposées, motif de refus, requête exécutée, durée, coût |

### Règles de l'import

- **Écarté** : station sans identifiant, en double ou au code postal invalide ; prix illisible, négatif, nul ou hors de 0,40–4,00 €/L ; date absente ou dans le futur.
- **Gardé avec une alerte** : station sans ville, sans département ou aux coordonnées invalides.
- **Import refusé, base inchangée** : flux inaccessible, colonne manquante, import déjà en cours, ou perte de plus de la moitié des prix en base.

## 5. Règles de sécurité du SQL (à respecter strictement)

Le SQL généré par l'IA n'est **jamais** exécuté sans passer ces contrôles :
1. **Une seule instruction**, de type **SELECT** uniquement (refus de INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, COPY, etc.).
2. **Tables et colonnes autorisées** uniquement (liste blanche du schéma métier ; aucune table système).
3. **LIMIT** imposé (ajouté si absent, plafonné à 500 lignes).
4. Exécution avec un **utilisateur PostgreSQL en lecture seule**, dédié à l'agent.
5. **Délai maximal** d'exécution (`statement_timeout`, 5 s).
6. Toute requête refusée est journalisée avec le motif.

Précisions sur la mise en œuvre :

- **Tout ce qui n'est pas autorisé est refusé**, y compris les fonctions : `avg` ou `round` passent, `pg_sleep` ou `set_config` non.
- **La requête exécutée est réécrite** à partir de l'analyse de `sqlglot` : ce qui est exécuté est exactement ce qui a été contrôlé.
- **Deux barrières indépendantes** : même sans validateur, le compte de l'agent ne peut lire que `stations`, `current_prices`, `price_history` et `daily_prices`, sans rien modifier.
- **Les chiffres viennent de la base** : l'IA écrit une phrase à trous (`{prix}`), complétée par le programme. Une phrase contenant un nombre absent de la question et de la requête est remplacée par une phrase neutre.
- **Une seule correction** : après un refus du validateur, une erreur SQL ou une réponse illisible, l'IA a droit à un second essai.

## 6. API

| Méthode | Route | Rôle |
|---|---|---|
| `POST` | `/ask` | Question → `{ answer, sql, columns, rows, chart, refused, latency_ms }` |
| `POST` | `/etl/run` | Lancer un import manuellement |
| `GET` | `/etl/status` | Dernier import : date, lignes chargées, rejetées, rapport |
| `GET` | `/logs` | Journal des questions |
| `GET` | `/health` | État du service |

## 7. Évaluation

`questions.jsonl` contient au moins **30 questions** :
- ~22 questions avec une **requête SQL de référence** écrite à la main ;
- ~8 questions à **refuser** (hors sujet, données absentes, demande de suppression ou de modification).

Pour garantir des résultats reproductibles, l'évaluation tourne sur un **jeu de données figé** (`eval/fixtures/`), pas sur les données en direct.

`python -m eval.run_eval` calcule et enregistre dans `eval/results.md` :
- **exactitude des résultats** : le résultat de la requête générée est identique à celui de la requête de référence ;
- **taux de refus correct** ;
- **taux de requêtes bloquées par le validateur** ;
- **temps de réponse moyen** et **coût moyen estimé** par question.

Les scores obtenus sont repris dans ce README (section « Résultats »), avec les échecs expliqués.

## 8. Interface

- Design **minimaliste et professionnel**, responsive, cohérent avec DocuSure.
- Champ de question avec 3 exemples cliquables.
- Réponse en une phrase, tableau, **graphique** (Chart.js) quand c'est pertinent.
- Bloc dépliable « Voir la requête SQL ».
- Badge distinct quand l'agent refuse ; bandeau indiquant la date du dernier import.

## 9. Qualité

- Tests : nettoyage (prix aberrants, doublons), upsert idempotent, **validateur SQL** (requêtes interdites bloquées, LIMIT ajouté), routes API (LLM simulé, aucune clé nécessaire), composants front.
- Code typé, fonctions courtes, commentaires utiles en français.
- CI GitHub Actions verte avant chaque publication ; badge dans le README.
- Aucune clé API dans le code : tout passe par `.env` (`.env` dans `.gitignore`).

## 10. Installer et lancer

### Prérequis

| Outil | Version | Utilité | Nécessaire pour |
|---|---|---|---|
| [Git](https://git-scm.com/downloads) | récente | récupérer et versionner le code | tout |
| [Docker](https://docs.docker.com/get-docker/) avec Compose v2 | récente | base, API, scheduler et interface en conteneurs | tout |
| Clé API [Groq](https://console.groq.com/keys), Mistral ou OpenAI | – | génération du SQL | poser des questions, évaluer |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | récente | installe Python 3.12 et les dépendances de l'API | développer l'API hors Docker |
| [Node.js](https://nodejs.org/) | 22 | interface et ses tests | développer le front-end hors Docker |

PostgreSQL et Python n'ont pas à être installés à la main : Docker fournit le premier, Docker ou uv le second.

### Configuration

Variables de `.env` (modèle dans `.env.example`). :

| Variable | Rôle |
|---|---|
| `LLM_PROVIDER` | `groq`, `mistral` ou `openai` |
| `GROQ_API_KEY`, `MISTRAL_API_KEY`, `OPENAI_API_KEY` | clé du fournisseur choisi (une seule suffit) |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | compte propriétaire : migrations et imports |
| `ETL_INTERVAL_MINUTES` | minutes entre deux imports automatiques, `60` par défaut |
| `POSTGRES_PORT` | port de la base sur le PC, `5434` par défaut (DocuSure utilise `5433`) |
| `AGENT_DB_USER`, `AGENT_DB_PASSWORD` | compte **en lecture seule** utilisé par l'agent (section 5) |

### Lancement

Utilisable dès maintenant (base, API et imports) :

```bash
cp .env.example .env                                # puis renseigner GROQ_API_KEY
docker compose build
docker compose run --rm api alembic upgrade head    # préparer la base
docker compose up -d                                # le premier import démarre tout seul
docker compose logs scheduler                       # voir le rapport de qualité
```

Le service `scheduler` importe les prix au démarrage, puis toutes les heures, tant que Docker tourne.
Pour lancer un import à la main, sans risque de doublons : `docker compose exec api python -m app.etl.run`.

<http://localhost:8000/health> doit répondre `{"status":"ok","database":"ok"}`.

Poser une question, depuis <http://localhost:8000/docs> (route `POST /ask`) ou en ligne de commande :

```bash
curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Quel est le gazole le moins cher à Versailles ?"}'
```

- Interface (week-end 3) : <http://localhost:5173>
- Documentation de l'API : <http://localhost:8000/docs>

DocuSure utilise aussi les ports 8000 et 5173 : l'arrêter avant de lancer DataSage.

### Développer

La base doit tourner (`docker compose up -d db`). uv installe Python 3.12 et les dépendances :

```bash
cd api
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Créer une migration après avoir modifié les tables, la relire, puis l'appliquer :

```bash
uv run alembic revision --autogenerate -m "description"
uv run alembic upgrade head
```

## 11. Plan de réalisation (week-ends)

- [x] **Week-end 1** : Docker, schéma PostgreSQL + Alembic, ETL complet (extraction, nettoyage, upsert, historique, rapport de qualité), planification, tests de l'ETL.
- [x] **Week-end 2** : agent text-to-SQL, validateur SQL et utilisateur lecture seule, route `/ask`, journal, tests du validateur.
- [ ] **Week-end 3** : interface Vue + graphiques, jeu de test figé + évaluation, CI, captures d'écran, vidéo de démonstration (< 1 min), section « Résultats », publication.

## 12. À ne pas faire

- Ne pas inventer de résultats : les scores affichés sont ceux produits par `run_eval.py`.
- Ne jamais exécuter un SQL généré sans le validateur, même en développement.
- Ne pas versionner de données volumineuses : seulement un petit échantillon figé pour l'évaluation et les tests.
- Ne pas ajouter de fonctionnalités hors périmètre sans les noter dans « Évolutions possibles ».

## 13. Résultats

Pas encore mesurés. Cette section reprendra les scores de `eval/results.md`, avec les échecs expliqués.

## 14. Évolutions possibles

- Enregistrer `daily_prices` dans une table : avec 6 mois d'historique simulé, une question sur un carburant prend environ 2 s, mais 7 s sur tous les carburants à la fois, au-delà de la limite de 5 s.
- Ajouter une deuxième source de données publique (nouvelle classe `Source`).
