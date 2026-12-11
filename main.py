"""Command-line entry point."""
import argparse
import logging
from pathlib import Path

from src.config import read_object, validate
from src.pipeline import run

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="Collect and normalize job postings")
    parser.add_argument("--config", type=Path, default=ROOT / "config/search_config.json")
    parser.add_argument("--companies", type=Path, default=ROOT / "config/companies.json")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        config, companies = validate(read_object(args.config), read_object(args.companies))
        stats = run(config, companies, ROOT / config.get("output_dir", "data/processed"))
    except (OSError, ValueError) as error:
        logging.error("%s", error)
        return 2
    print(f"Mode: {stats['mode']} | Searches: {stats['active_searches']}/{stats['configured_searches']}"
          f" | Sources queried: {stats['sources_successfully_queried']}"
          f"/{stats['enabled_sources']} | Raw: {stats['raw_postings']} | Invalid: {stats['invalid_records']}"
          f" | Duplicates: {stats['duplicates_removed']} | Exported: {stats['unique_postings_exported']}"
          f" | Time: {stats['elapsed_seconds']:.2f}s")
    print(f"Source outcomes: {stats['sources_by_attempt_status']}")
    retrieval = stats["retrieval_totals"]
    print(f"Sitemap entries: {retrieval.get('discovered_urls', 0)}"
          f" | Structured records: {retrieval.get('structured_records', 0)}"
          f" | Detail attempts: {retrieval.get('detail_attempted', 0)}"
          f" | Publisher-confirmed inactive: {retrieval.get('inactive', 0)}")
    print(f"Descriptions: {sum(count for status, count in stats['description_availability'].items() if status != 'missing')}"
          f" | Structured salaries: {stats['salary_available']} | Direct application URLs: {stats['application_url_available']}")
    print(f"Jobs: {stats['output_file']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
