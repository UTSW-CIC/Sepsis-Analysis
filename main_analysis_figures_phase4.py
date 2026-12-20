"""Composition root for Phase 4 aggregate figure generation."""

import argparse
from pathlib import Path

from src_strategy.analysis.figure_pipeline import Phase4FigurePipeline


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Create Phase 4 figures from a completed aggregate analysis bundle."
        )
    )
    parser.add_argument(
        "--analysis-dir",
        required=True,
        type=Path,
        help="Completed directory produced by main_analysis_phase4.py",
    )
    parser.add_argument(
        "--output-dir",
        required=True,
        type=Path,
        help="New or empty directory for figures and their manifest",
    )
    return parser.parse_args()


if __name__ == "__main__":
    # TODO: Uncomment when you are running the batch script
    # arguments = parse_arguments()
    # Phase4FigurePipeline(
    #     analysis_dir=arguments.analysis_dir,
    #     output_dir=arguments.output_dir,
    # ).run()

    # Phase4FigurePipeline(
    #     analysis_dir=Path("./output_phase4_20261114T212724Z__70421eeb2096__cfg-2debc358c056_icu_pathways"),
    #     output_dir=Path("./output_phase4_figures_20261114T212724Z__70421eeb2096__cfg-2debc358c056_icu_pathways_latest_icu_rate")
    # ).run()

    Phase4FigurePipeline(
        analysis_dir=Path("./output_phase5_debug_runs_attribution"),
        output_dir=Path("./output_phase5_debug_runs_attribution_figures")
    ).run()
