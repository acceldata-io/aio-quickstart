"""BIRD databases, one at a time, from a Hugging Face mirror.

The official release is a single archive; this mirror keeps each database as
its own file. The revision is pinned so the data (and with it every expected
answer) cannot change under us. BIRD is CC BY-SA 4.0: https://bird-bench.github.io

BIRD has two parts. The dev databases are the benchmark's test set; the train
part holds many more, each with its own questions. Both have the same fields.
"""

from __future__ import annotations

import json

from huggingface_hub import hf_hub_download
from sqlalchemy import Engine, create_engine

REPO = "prem-research/birdbench"
REVISION = "4d033eb86e648b20a6cad11fe1c51b46cc0e185d"

# part -> (folder of the .sqlite files, file of the questions)
PARTS = {
    "dev": ("validation/dev_databases", "validation/validation.json"),
    "train": ("train/train_databases", "train/train.json"),
}

DATABASES = {  # name: (size of the .sqlite file in MB, part)
    "superhero": (0.2, "dev"), "student_club": (2.6, "dev"), "toxicology": (2.7, "dev"),
    "thrombosis_prediction": (7.3, "dev"), "california_schools": (11.1, "dev"),
    "formula_1": (22.4, "dev"), "debit_card_specializing": (34.6, "dev"),
    "financial": (71.3, "dev"), "card_games": (261.8, "dev"),
    "codebase_community": (481.4, "dev"), "european_football_2": (597.8, "dev"),
    # train: patients with SSN, passport and address; bank clients with phone and email
    "synthea": (38.6, "train"), "retail_complains": (25.1, "train"),
}


def _download(filename: str) -> str:
    return hf_hub_download(REPO, filename, repo_type="dataset", revision=REVISION)


def clean(db: str) -> Engine:
    """BIRD's untouched copy of `db`. Nothing in this app writes to it, so it
    always holds the true data: the expected answers are computed here."""
    folder = PARTS[DATABASES[db][1]][0]
    return create_engine(f"sqlite:///{_download(f'{folder}/{db}/{db}.sqlite')}")


def source(db: str) -> Engine:
    """Same as clean(), saying so when a download is about to start."""
    print(f"Fetching BIRD {db} ({DATABASES[db][0]} MB; downloaded once, then kept) ...")
    return clean(db)


def _questions_of(part: str) -> list[dict]:
    with open(_download(PARTS[part][1])) as f:
        return json.load(f)


def question_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    for part in PARTS:
        for q in _questions_of(part):
            counts[q["db_id"]] = counts.get(q["db_id"], 0) + 1
    return counts


def questions(db: str) -> list[dict]:
    items = _questions_of(DATABASES[db][1])
    return [
        {
            "id": f"{db}_{n}",
            "question": q["question"],
            "evidence": q.get("evidence") or "",
            "sql": q["SQL"],
        }
        for n, q in enumerate(i for i in items if i["db_id"] == db)
    ]
