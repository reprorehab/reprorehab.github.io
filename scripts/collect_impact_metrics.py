"""Collect GitHub Organization and Zenodo Community impact metrics for NIH R25 reporting."""

from __future__ import annotations

import argparse
import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

GITHUB_API_BASE_URL = "https://api.github.com"
ZENODO_API_BASE_URL = "https://zenodo.org/api"
DEFAULT_GITHUB_ORGANIZATION = "reprorehab"
DEFAULT_ZENODO_COMMUNITY = "reprorehab"
DEFAULT_OUTPUT_DIRECTORY = Path("reports")
DEFAULT_USER_AGENT = "reprorehab-impact-metrics/1.0"
GRANT_AWARD_NUMBER = "R25HD105583"

REQUEST_TIMEOUT_IN_SECONDS = 30
GITHUB_ITEMS_PER_PAGE = 100
ZENODO_ITEMS_PER_PAGE = 25
FIRST_PAGE_NUMBER = 1
PAGE_INCREMENT = 1
DEFAULT_METRIC_COUNT = 0
JSON_INDENTATION_SPACES = 2

CSV_FIELD_NAMES = (
    "name",
    "is_private",
    "is_archived",
    "stars",
    "forks",
    "open_issues",
    "license_identifier",
    "pushed_at",
    "url",
)

JSON_SNAPSHOT_FILENAME = "impact_metrics.json"
MARKDOWN_REPORT_FILENAME = "impact_metrics_summary.md"
CSV_SUMMARY_FILENAME = "github_repositories.csv"


def build_github_headers(github_token: str | None) -> dict[str, str]:
    """Build HTTP headers for GitHub REST API requests."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": DEFAULT_USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"
    return headers


def build_zenodo_headers(zenodo_token: str | None) -> dict[str, str]:
    """Build HTTP headers for Zenodo REST API requests."""
    headers = {
        "Accept": "application/json",
        "User-Agent": DEFAULT_USER_AGENT,
    }
    if zenodo_token:
        headers["Authorization"] = f"Bearer {zenodo_token}"
    return headers


def fetch_github_organization_metrics(
    organization_name: str,
    github_token: str | None = None,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """Fetch paginated repository metadata and aggregate public counts for a GitHub organization."""
    http_session = session if session is not None else requests.Session()
    headers = build_github_headers(github_token)
    endpoint_url = f"{GITHUB_API_BASE_URL}/orgs/{organization_name}/repos"

    raw_repositories: list[dict[str, Any]] = []
    page_number = FIRST_PAGE_NUMBER
    has_more_pages = True

    while has_more_pages:
        query_parameters = {
            "type": "all",
            "per_page": GITHUB_ITEMS_PER_PAGE,
            "page": page_number,
            "sort": "full_name",
        }
        response = http_session.get(
            endpoint_url,
            headers=headers,
            params=query_parameters,
            timeout=REQUEST_TIMEOUT_IN_SECONDS,
        )
        response.raise_for_status()
        page_items = response.json()
        if not isinstance(page_items, list):
            raise ValueError(
                f"Expected list response from GitHub API page {page_number}, got {type(page_items).__name__}."
            )
        raw_repositories.extend(page_items)
        has_more_pages = len(page_items) == GITHUB_ITEMS_PER_PAGE
        page_number += PAGE_INCREMENT

    public_repositories = 0
    private_repositories = 0
    active_public_repositories = 0
    archived_public_repositories = 0
    total_stars = 0
    total_forks = 0
    total_open_issues = 0
    repository_summaries: list[dict[str, Any]] = []

    for repository in raw_repositories:
        is_private = bool(repository.get("private", False))
        is_archived = bool(repository.get("archived", False))
        license_metadata = repository.get("license")
        license_identifier = ""
        if isinstance(license_metadata, dict):
            license_identifier = str(license_metadata.get("spdx_id") or "")

        stars_count = int(repository.get("stargazers_count") or DEFAULT_METRIC_COUNT)
        forks_count = int(repository.get("forks_count") or DEFAULT_METRIC_COUNT)
        open_issues_count = int(repository.get("open_issues_count") or DEFAULT_METRIC_COUNT)

        if is_private:
            private_repositories += 1
        else:
            public_repositories += 1
            total_stars += stars_count
            total_forks += forks_count
            total_open_issues += open_issues_count
            if is_archived:
                archived_public_repositories += 1
            else:
                active_public_repositories += 1

        repository_summaries.append(
            {
                "name": str(repository.get("name") or ""),
                "is_private": is_private,
                "is_archived": is_archived,
                "stars": stars_count,
                "forks": forks_count,
                "open_issues": open_issues_count,
                "license_identifier": license_identifier,
                "pushed_at": str(repository.get("pushed_at") or ""),
                "url": str(repository.get("html_url") or ""),
            }
        )

    return {
        "organization": organization_name,
        "total_repositories": len(raw_repositories),
        "public_repositories": public_repositories,
        "private_repositories": private_repositories,
        "active_public_repositories": active_public_repositories,
        "archived_public_repositories": archived_public_repositories,
        "total_stars": total_stars,
        "total_forks": total_forks,
        "total_open_issues": total_open_issues,
        "repositories": repository_summaries,
    }


def fetch_zenodo_community_metrics(
    community_identifier: str,
    zenodo_token: str | None = None,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """Fetch paginated Zenodo community records and aggregate view and download statistics."""
    http_session = session if session is not None else requests.Session()
    headers = build_zenodo_headers(zenodo_token)
    endpoint_url = f"{ZENODO_API_BASE_URL}/records"

    raw_records: list[dict[str, Any]] = []
    page_number = FIRST_PAGE_NUMBER
    has_more_pages = True

    while has_more_pages:
        query_parameters = {
            "communities": community_identifier,
            "size": ZENODO_ITEMS_PER_PAGE,
            "page": page_number,
        }
        response = http_session.get(
            endpoint_url,
            headers=headers,
            params=query_parameters,
            timeout=REQUEST_TIMEOUT_IN_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError(
                f"Expected dictionary response from Zenodo API page {page_number}, got {type(payload).__name__}."
            )
        hits_container = payload.get("hits")
        if not isinstance(hits_container, dict):
            raise ValueError(
                f"Zenodo API response on page {page_number} is missing the 'hits' object."
            )
        page_items = hits_container.get("hits", [])
        if not isinstance(page_items, list):
            raise ValueError(
                f"Expected list for Zenodo 'hits.hits' on page {page_number}, got {type(page_items).__name__}."
            )
        raw_records.extend(page_items)
        has_more_pages = len(page_items) == ZENODO_ITEMS_PER_PAGE
        page_number += PAGE_INCREMENT

    total_views = 0
    total_unique_views = 0
    total_downloads = 0
    total_unique_downloads = 0
    record_summaries: list[dict[str, Any]] = []

    for record in raw_records:
        metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
        statistics = record.get("stats") if isinstance(record.get("stats"), dict) else {}

        views_count = int(statistics.get("views") or DEFAULT_METRIC_COUNT)
        unique_views_count = int(statistics.get("unique_views") or DEFAULT_METRIC_COUNT)
        downloads_count = int(statistics.get("downloads") or DEFAULT_METRIC_COUNT)
        unique_downloads_count = int(statistics.get("unique_downloads") or DEFAULT_METRIC_COUNT)

        total_views += views_count
        total_unique_views += unique_views_count
        total_downloads += downloads_count
        total_unique_downloads += unique_downloads_count

        record_summaries.append(
            {
                "title": str(metadata.get("title") or ""),
                "doi": str(record.get("doi") or ""),
                "version": str(metadata.get("version") or ""),
                "publication_date": str(metadata.get("publication_date") or ""),
                "views": views_count,
                "unique_views": unique_views_count,
                "downloads": downloads_count,
                "unique_downloads": unique_downloads_count,
            }
        )

    return {
        "community": community_identifier,
        "total_records": len(record_summaries),
        "total_views": total_views,
        "total_unique_views": total_unique_views,
        "total_downloads": total_downloads,
        "total_unique_downloads": total_unique_downloads,
        "records": record_summaries,
    }


def format_markdown_report(metrics_snapshot: dict[str, Any]) -> str:
    """Format an impact metrics snapshot as a Markdown summary suitable for NIH RPPR reporting."""
    github_metrics = metrics_snapshot["github"]
    zenodo_metrics = metrics_snapshot.get("zenodo")
    generated_at_utc = metrics_snapshot["generated_at_utc"]

    lines = [
        "# ReproRehab NIH R25 Impact Metrics",
        "",
        f"- **Grant Award:** `{GRANT_AWARD_NUMBER}`",
        f"- **Generated (UTC):** `{generated_at_utc}`",
        f"- **GitHub Organization:** `https://github.com/{github_metrics['organization']}`",
        "",
        "## GitHub Organization Summary",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| Total Repositories | {github_metrics['total_repositories']} |",
        f"| Public Repositories | {github_metrics['public_repositories']} |",
        f"| Active Public Repositories | {github_metrics['active_public_repositories']} |",
        f"| Archived Public Repositories | {github_metrics['archived_public_repositories']} |",
        f"| Total Stars (Public) | {github_metrics['total_stars']} |",
        f"| Total Forks (Public) | {github_metrics['total_forks']} |",
        f"| Total Open Issues (Public) | {github_metrics['total_open_issues']} |",
        "",
        "## Zenodo Community Summary",
        "",
    ]

    if zenodo_metrics is None:
        lines.extend(
            [
                "Skipped for this run (`--skip-zenodo` enabled).",
                "",
            ]
        )
    else:
        lines.extend(
            [
                f"- **Community:** `https://zenodo.org/communities/{zenodo_metrics['community']}`",
                "",
                "| Metric | Value |",
                "| :--- | ---: |",
                f"| Published Records | {zenodo_metrics['total_records']} |",
                f"| Total Views | {zenodo_metrics['total_views']} |",
                f"| Total Unique Views | {zenodo_metrics['total_unique_views']} |",
                f"| Total Downloads | {zenodo_metrics['total_downloads']} |",
                f"| Total Unique Downloads | {zenodo_metrics['total_unique_downloads']} |",
                "",
            ]
        )
        if zenodo_metrics["records"]:
            lines.extend(
                [
                    "### Zenodo Records",
                    "",
                    "| Title | DOI | Version | Published | Views | Downloads |",
                    "| :--- | :--- | :--- | :--- | ---: | ---: |",
                ]
            )
            for record in zenodo_metrics["records"]:
                lines.append(
                    f"| {record['title']} | {record['doi']} | {record['version']} "
                    f"| {record['publication_date']} | {record['views']} | {record['downloads']} |"
                )
            lines.append("")

    lines.extend(
        [
            "## GitHub Repositories",
            "",
            "| Repository | Visibility | Status | Stars | Forks | Open Issues | License |",
            "| :--- | :--- | :--- | ---: | ---: | ---: | :--- |",
        ]
    )

    for repository in github_metrics["repositories"]:
        visibility_label = "Private" if repository["is_private"] else "Public"
        status_label = "Archived" if repository["is_archived"] else "Active"
        license_label = repository["license_identifier"] or "None"
        lines.append(
            f"| {repository['name']} | {visibility_label} | {status_label} "
            f"| {repository['stars']} | {repository['forks']} "
            f"| {repository['open_issues']} | {license_label} |"
        )

    lines.append("")
    return "\n".join(lines)


def write_csv_summary(metrics_snapshot: dict[str, Any], output_path: Path) -> None:
    """Write per-repository GitHub metrics to a CSV file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELD_NAMES)
        writer.writeheader()
        for repository in metrics_snapshot["github"]["repositories"]:
            writer.writerow(repository)


def write_json_snapshot(metrics_snapshot: dict[str, Any], output_path: Path) -> None:
    """Write the complete impact metrics snapshot to a formatted JSON file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    serialized_snapshot = json.dumps(metrics_snapshot, indent=JSON_INDENTATION_SPACES)
    output_path.write_text(f"{serialized_snapshot}\n", encoding="utf-8")


def collect_and_write_metrics(
    organization_name: str,
    community_identifier: str,
    output_directory: Path,
    github_token: str | None = None,
    zenodo_token: str | None = None,
    should_skip_zenodo: bool = False,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """Collect GitHub and optional Zenodo metrics and write JSON, Markdown, and CSV outputs."""
    github_metrics = fetch_github_organization_metrics(
        organization_name=organization_name,
        github_token=github_token,
        session=session,
    )
    zenodo_metrics: dict[str, Any] | None = None
    if not should_skip_zenodo:
        zenodo_metrics = fetch_zenodo_community_metrics(
            community_identifier=community_identifier,
            zenodo_token=zenodo_token,
            session=session,
        )

    metrics_snapshot: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "github": github_metrics,
        "zenodo": zenodo_metrics,
    }

    output_directory.mkdir(parents=True, exist_ok=True)
    write_json_snapshot(metrics_snapshot, output_directory / JSON_SNAPSHOT_FILENAME)
    write_csv_summary(metrics_snapshot, output_directory / CSV_SUMMARY_FILENAME)
    markdown_report = format_markdown_report(metrics_snapshot)
    (output_directory / MARKDOWN_REPORT_FILENAME).write_text(markdown_report, encoding="utf-8")
    return metrics_snapshot


def parse_command_line_arguments(argument_list: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line options for the impact metrics collector."""
    parser = argparse.ArgumentParser(
        description="Collect ReproRehab GitHub and Zenodo metrics for NIH R25 reporting."
    )
    parser.add_argument(
        "--organization",
        default=DEFAULT_GITHUB_ORGANIZATION,
        help="GitHub organization name to inspect.",
    )
    parser.add_argument(
        "--zenodo-community",
        default=DEFAULT_ZENODO_COMMUNITY,
        help="Zenodo community slug to inspect.",
    )
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=DEFAULT_OUTPUT_DIRECTORY,
        help="Directory where JSON, Markdown, and CSV snapshots are written.",
    )
    parser.add_argument(
        "--skip-zenodo",
        action="store_true",
        help="Skip Zenodo API requests and collect GitHub metrics only.",
    )
    return parser.parse_args(argument_list)


def run_command_line_interface() -> None:
    """Execute the impact metrics collector using command-line arguments and environment tokens."""
    arguments = parse_command_line_arguments()
    github_token = os.environ.get("GITHUB_TOKEN") or None
    zenodo_token = os.environ.get("ZENODO_TOKEN") or None

    try:
        snapshot = collect_and_write_metrics(
            organization_name=arguments.organization,
            community_identifier=arguments.zenodo_community,
            output_directory=arguments.output_directory,
            github_token=github_token,
            zenodo_token=zenodo_token,
            should_skip_zenodo=bool(arguments.skip_zenodo),
        )
    except (requests.RequestException, ValueError, OSError) as error:
        raise SystemExit(f"Failed to collect ReproRehab impact metrics: {error}") from error

    github_metrics = snapshot["github"]
    print(
        f"Collected metrics for {github_metrics['total_repositories']} GitHub repositories "
        f"({github_metrics['public_repositories']} public) into {arguments.output_directory}."
    )


if __name__ == "__main__":
    run_command_line_interface()
