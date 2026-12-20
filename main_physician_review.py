"""Prepare an internal physician-review bundle from one completed clinical run."""

import argparse
from pathlib import Path

from src_strategy.physician_review import prepare_physician_review_bundle


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prepare normalized evidence for the physician-review dashboard."
    )
    parser.add_argument(
        "--clinical-run-dir",
        required=True,
        type=Path,
        help="Completed versioned directory produced by main_strategy_phase4.py",
    )
    parser.add_argument(
        "--physician-file",
        required=True,
        type=Path,
        help="Cleaned physician CSV with EncounterEpicCsn, Reviewer, POA, Severity",
    )
    parser.add_argument(
        "--output-dir",
        required=True,
        type=Path,
        help="A new path for the sensitive review bundle",
    )
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    tables = prepare_physician_review_bundle(
        arguments.clinical_run_dir,
        arguments.physician_file,
        arguments.output_dir,
    )
    print(
        "Physician-review bundle completed: "
        + ", ".join(
            f"{filename}={dataframe.height} rows"
            for filename, dataframe in tables.items()
        )
    )
