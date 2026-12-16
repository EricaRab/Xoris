"""Benchmark de latence des endpoints HTTP de xMatch (XORIS).

Mesure le temps de réponse de ``/api/rank-cvs`` ou ``/api/detailed-analyze``
pour un jeu de fichiers CV + une offre d'emploi, puis exporte les résultats
(médiane, moyenne, min, max, mesures) dans un fichier CSV.

Exemple :
    python benchmark_latency.py \\
        --case "V3 fallback" \\
        --endpoint http://127.0.0.1:8000/api/detailed-analyze \\
        --jd toy_dataset/Offre.txt \\
        --cvs toy_dataset/CV3_Data_Engineer.txt \\
        --repeats 10 --warmup 1 \\
        --output benchmark_results.csv
"""
from __future__ import annotations

import argparse
import csv
import mimetypes
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import requests


@dataclass
class BenchmarkResult:
    case_name: str
    times: list[float]

    @property
    def median(self) -> float:
        return statistics.median(self.times)

    @property
    def mean(self) -> float:
        return statistics.mean(self.times)

    @property
    def minimum(self) -> float:
        return min(self.times)

    @property
    def maximum(self) -> float:
        return max(self.times)


def _mime_type(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        return "application/pdf"
    return mimetypes.guess_type(path.name)[0] or "text/plain"


def run_analysis_request(
    endpoint_url: str,
    jd_path: Path,
    cv_paths: list[Path],
    token: Optional[str] = None,
    timeout: int = 900,
) -> float:
    """Envoie une requête au endpoint et retourne sa durée en secondes."""
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    files = []
    opened_files = []

    try:
        jd_file = open(jd_path, "rb")
        opened_files.append(jd_file)

        if jd_path.suffix.lower() == ".pdf":
            files.append(("jd_file", (jd_path.name, jd_file, "application/pdf")))
        else:
            # Pour un JD texte, le contenu est transmis dans le champ jd_text
            files.append(("jd_text", (None, jd_file.read().decode("utf-8", errors="replace"))))

        for cv_path in cv_paths:
            cv_file = open(cv_path, "rb")
            opened_files.append(cv_file)
            files.append(
                (
                    "cv_files" if "rank-cvs" in endpoint_url else "cv_file",
                    (cv_path.name, cv_file, _mime_type(cv_path)),
                )
            )

        data = {
            "job_title": "Benchmark Job",
            "department": "Benchmark",
            "experience_level": "Benchmark",
        }
        if "detailed-analyze" in endpoint_url:
            data["use_llm"] = "false"
        if "analyze-and-save" in endpoint_url:
            data["use_llm"] = "false"

        start = time.perf_counter()
        response = requests.post(
            endpoint_url,
            headers=headers,
            data=data,
            files=files,
            timeout=timeout,
        )
        elapsed = time.perf_counter() - start

        response.raise_for_status()
        return elapsed

    finally:
        for f in opened_files:
            f.close()


def benchmark_case(
    case_name: str,
    endpoint_url: str,
    jd_path: Path,
    cv_paths: list[Path],
    repeats: int = 10,
    warmup: int = 1,
    token: Optional[str] = None,
) -> BenchmarkResult:
    """Répète les mesures (avec échauffement) et retourne les statistiques."""
    times: list[float] = []

    print(f"\n=== Benchmark : {case_name} ===")

    total_runs = warmup + repeats

    for i in range(total_runs):
        elapsed = run_analysis_request(
            endpoint_url=endpoint_url,
            jd_path=jd_path,
            cv_paths=cv_paths,
            token=token,
        )

        if i < warmup:
            print(f"Échauffement {i + 1}/{warmup} : {elapsed:.2f}s")
        else:
            times.append(elapsed)
            print(f"Mesure {i - warmup + 1}/{repeats} : {elapsed:.2f}s")

    result = BenchmarkResult(case_name=case_name, times=times)

    print(f"Médiane : {result.median:.2f}s")
    print(f"Moyenne : {result.mean:.2f}s")
    print(f"Min     : {result.minimum:.2f}s")
    print(f"Max     : {result.maximum:.2f}s")

    return result


def save_results_csv(results: list[BenchmarkResult], output_path: Path) -> None:
    """Enregistre les résultats au format CSV (pour le rapport ou le README)."""
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        writer.writerow(
            [
                "case",
                "median_seconds",
                "mean_seconds",
                "min_seconds",
                "max_seconds",
                "all_runs_seconds",
            ]
        )

        for result in results:
            writer.writerow(
                [
                    result.case_name,
                    round(result.median, 2),
                    round(result.mean, 2),
                    round(result.minimum, 2),
                    round(result.maximum, 2),
                    "; ".join(str(round(t, 2)) for t in result.times),
                ]
            )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Benchmark de latence des endpoints xMatch (XORIS)"
    )

    parser.add_argument(
        "--case",
        required=True,
        help="Nom du cas mesuré, par ex. : V1, V2, V3, V3 fallback",
    )

    parser.add_argument(
        "--endpoint",
        required=True,
        help="URL du endpoint à mesurer, par ex. http://127.0.0.1:8000/api/detailed-analyze",
    )

    parser.add_argument(
        "--jd",
        required=True,
        help="Chemin vers le fichier de l'offre d'emploi (PDF ou TXT)",
    )

    parser.add_argument(
        "--cvs",
        nargs="+",
        required=True,
        help="Chemins vers les fichiers CV (PDF ou TXT)",
    )

    parser.add_argument(
        "--repeats",
        type=int,
        default=10,
        help="Nombre de mesures prises en compte (défaut : 10)",
    )

    parser.add_argument(
        "--warmup",
        type=int,
        default=1,
        help="Nombre d'exécutions d'échauffement non comptées (défaut : 1)",
    )

    parser.add_argument(
        "--token",
        default=None,
        help="Jeton JWT si le endpoint exige une authentification",
    )

    parser.add_argument(
        "--output",
        default="benchmark_results.csv",
        help="Fichier CSV de sortie (défaut : benchmark_results.csv)",
    )

    args = parser.parse_args()

    result = benchmark_case(
        case_name=args.case,
        endpoint_url=args.endpoint,
        jd_path=Path(args.jd),
        cv_paths=[Path(p) for p in args.cvs],
        repeats=args.repeats,
        warmup=args.warmup,
        token=args.token,
    )

    save_results_csv([result], Path(args.output))

    print(f"\nRésultats enregistrés dans : {args.output}")


if __name__ == "__main__":
    main()
