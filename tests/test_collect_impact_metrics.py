"""Unit tests for the ReproRehab NIH R25 impact metrics collector."""

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import requests

SCRIPTS_DIRECTORY = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIRECTORY))

from collect_impact_metrics import (
    GITHUB_ITEMS_PER_PAGE,
    ZENODO_ITEMS_PER_PAGE,
    build_github_headers,
    build_zenodo_headers,
    collect_and_write_metrics,
    fetch_github_organization_metrics,
    fetch_zenodo_community_metrics,
    format_markdown_report,
    parse_command_line_arguments,
    write_csv_summary,
    write_json_snapshot,
)

EXPECTED_GITHUB_TOTAL_REPOSITORIES = 3
EXPECTED_GITHUB_PUBLIC_REPOSITORIES = 2
EXPECTED_GITHUB_ARCHIVED_REPOSITORIES = 1
EXPECTED_GITHUB_ACTIVE_REPOSITORIES = 1
EXPECTED_GITHUB_TOTAL_STARS = 12
EXPECTED_GITHUB_TOTAL_FORKS = 5
EXPECTED_GITHUB_TOTAL_OPEN_ISSUES = 3
EXPECTED_ZENODO_TOTAL_RECORDS = 2
EXPECTED_ZENODO_TOTAL_VIEWS = 150
EXPECTED_ZENODO_TOTAL_UNIQUE_VIEWS = 120
EXPECTED_ZENODO_TOTAL_DOWNLOADS = 60
EXPECTED_ZENODO_TOTAL_UNIQUE_DOWNLOADS = 45
EXPECTED_CSV_DATA_ROWS = 2


def create_mock_response(
    json_payload: object,
    status_code: int = 200,
    should_raise_http_error: bool = False,
) -> MagicMock:
    """Create a mock HTTP response supporting status checking and JSON decoding."""
    mock_response = MagicMock()
    mock_response.status_code = status_code
    mock_response.json.return_value = json_payload
    if should_raise_http_error:
        mock_response.raise_for_status.side_effect = requests.HTTPError("HTTP failure")
    else:
        mock_response.raise_for_status.return_value = None
    return mock_response


class TestBuildHeaders(unittest.TestCase):
    """Tests for API request header builders."""

    def test_build_github_headers_with_token(self) -> None:
        headers = build_github_headers("sample-github-token")
        self.assertEqual(headers["Authorization"], "Bearer sample-github-token")
        self.assertEqual(headers["Accept"], "application/vnd.github+json")

    def test_build_github_headers_without_token(self) -> None:
        headers = build_github_headers(None)
        self.assertNotIn("Authorization", headers)

    def test_build_zenodo_headers_with_token(self) -> None:
        headers = build_zenodo_headers("sample-zenodo-token")
        self.assertEqual(headers["Authorization"], "Bearer sample-zenodo-token")
        self.assertEqual(headers["Accept"], "application/json")

    def test_build_zenodo_headers_without_token(self) -> None:
        headers = build_zenodo_headers(None)
        self.assertNotIn("Authorization", headers)


class TestFetchGithubOrganizationMetrics(unittest.TestCase):
    """Tests for GitHub organization repository pagination and aggregation."""

    def test_fetch_github_metrics_paginates_and_aggregates(self) -> None:
        first_page_repositories = [
            {
                "name": f"repository-{repository_index}",
                "private": False,
                "archived": False,
                "stargazers_count": 0,
                "forks_count": 0,
                "open_issues_count": 0,
                "html_url": f"https://github.com/reprorehab/repository-{repository_index}",
                "pushed_at": "2026-12-01T00:00:00Z",
                "license": {"spdx_id": "CC-BY-4.0"},
            }
            for repository_index in range(GITHUB_ITEMS_PER_PAGE)
        ]
        second_page_repositories = [
            {
                "name": "bootcamp-archive",
                "private": False,
                "archived": False,
                "stargazers_count": 7,
                "forks_count": 3,
                "open_issues_count": 1,
                "html_url": "https://github.com/reprorehab/bootcamp-archive",
                "pushed_at": "2026-12-21T00:00:00Z",
                "license": {"spdx_id": "CC-BY-4.0"},
            },
            {
                "name": "2024-pod1",
                "private": False,
                "archived": True,
                "stargazers_count": 5,
                "forks_count": 2,
                "open_issues_count": 2,
                "html_url": "https://github.com/reprorehab/2024-pod1",
                "pushed_at": "2026-12-22T00:00:00Z",
                "license": {"spdx_id": "CC-BY-4.0"},
            },
            {
                "name": "private-backup",
                "private": True,
                "archived": True,
                "stargazers_count": 99,
                "forks_count": 99,
                "open_issues_count": 99,
                "html_url": "https://github.com/reprorehab/private-backup",
                "pushed_at": "2025-01-01T00:00:00Z",
                "license": None,
            },
        ]

        mock_session = MagicMock()
        mock_session.get.side_effect = [
            create_mock_response(first_page_repositories),
            create_mock_response(second_page_repositories),
        ]

        metrics = fetch_github_organization_metrics(
            organization_name="reprorehab",
            github_token="test-token",
            session=mock_session,
        )

        self.assertEqual(mock_session.get.call_count, 2)
        self.assertEqual(
            metrics["total_repositories"],
            GITHUB_ITEMS_PER_PAGE + EXPECTED_GITHUB_TOTAL_REPOSITORIES,
        )
        self.assertEqual(
            metrics["public_repositories"],
            GITHUB_ITEMS_PER_PAGE + EXPECTED_GITHUB_PUBLIC_REPOSITORIES,
        )
        self.assertEqual(
            metrics["archived_public_repositories"],
            EXPECTED_GITHUB_ARCHIVED_REPOSITORIES,
        )
        self.assertEqual(
            metrics["active_public_repositories"],
            GITHUB_ITEMS_PER_PAGE + EXPECTED_GITHUB_ACTIVE_REPOSITORIES,
        )
        self.assertEqual(metrics["total_stars"], EXPECTED_GITHUB_TOTAL_STARS)
        self.assertEqual(metrics["total_forks"], EXPECTED_GITHUB_TOTAL_FORKS)
        self.assertEqual(
            metrics["total_open_issues"],
            EXPECTED_GITHUB_TOTAL_OPEN_ISSUES,
        )

    def test_fetch_github_metrics_raises_on_http_error(self) -> None:
        mock_session = MagicMock()
        mock_session.get.return_value = create_mock_response(
            json_payload={"message": "Forbidden"},
            status_code=403,
            should_raise_http_error=True,
        )

        with self.assertRaises(requests.RequestException):
            fetch_github_organization_metrics(
                organization_name="reprorehab",
                session=mock_session,
            )


class TestFetchZenodoCommunityMetrics(unittest.TestCase):
    """Tests for Zenodo community record pagination and aggregation."""

    def test_fetch_zenodo_metrics_paginates_and_aggregates(self) -> None:
        first_page_records = [
            {
                "id": record_index,
                "doi": f"10.5281/zenodo.{record_index}",
                "metadata": {
                    "title": f"Record {record_index}",
                    "version": "1.0.0",
                    "publication_date": "2026-12-21",
                },
                "stats": {
                    "views": 0,
                    "unique_views": 0,
                    "downloads": 0,
                    "unique_downloads": 0,
                },
            }
            for record_index in range(ZENODO_ITEMS_PER_PAGE)
        ]
        second_page_records = [
            {
                "id": 25508211,
                "doi": "10.5281/zenodo.25508211",
                "metadata": {
                    "title": "ReproRehab Bootcamp Archive",
                    "version": "v1.0.0",
                    "publication_date": "2026-12-21",
                },
                "stats": {
                    "views": 100,
                    "unique_views": 80,
                    "downloads": 40,
                    "unique_downloads": 30,
                },
            },
            {
                "id": 25508212,
                "doi": "10.5281/zenodo.25508212",
                "metadata": {
                    "title": "ReproRehab 2025 Pod 3",
                    "version": "v2025.0",
                    "publication_date": "2027-01-20",
                },
                "stats": {
                    "views": 50,
                    "unique_views": 40,
                    "downloads": 20,
                    "unique_downloads": 15,
                },
            },
        ]

        mock_session = MagicMock()
        mock_session.get.side_effect = [
            create_mock_response({"hits": {"hits": first_page_records}}),
            create_mock_response({"hits": {"hits": second_page_records}}),
        ]

        metrics = fetch_zenodo_community_metrics(
            community_identifier="reprorehab",
            zenodo_token="zenodo-token",
            session=mock_session,
        )

        self.assertEqual(mock_session.get.call_count, 2)
        self.assertEqual(
            metrics["total_records"],
            ZENODO_ITEMS_PER_PAGE + EXPECTED_ZENODO_TOTAL_RECORDS,
        )
        self.assertEqual(metrics["total_views"], EXPECTED_ZENODO_TOTAL_VIEWS)
        self.assertEqual(
            metrics["total_unique_views"],
            EXPECTED_ZENODO_TOTAL_UNIQUE_VIEWS,
        )
        self.assertEqual(metrics["total_downloads"], EXPECTED_ZENODO_TOTAL_DOWNLOADS)
        self.assertEqual(
            metrics["total_unique_downloads"],
            EXPECTED_ZENODO_TOTAL_UNIQUE_DOWNLOADS,
        )

    def test_fetch_zenodo_metrics_raises_on_request_exception(self) -> None:
        mock_session = MagicMock()
        mock_session.get.side_effect = requests.ConnectionError("Network unreachable")

        with self.assertRaises(requests.RequestException):
            fetch_zenodo_community_metrics(
                community_identifier="reprorehab",
                session=mock_session,
            )


class TestFormattingAndWriters(unittest.TestCase):
    """Tests for Markdown, CSV, and JSON report generation."""

    def create_sample_snapshot(self, should_include_zenodo: bool = True) -> dict[str, object]:
        zenodo_metrics: dict[str, object] | None = None
        if should_include_zenodo:
            zenodo_metrics = {
                "community": "reprorehab",
                "total_records": 1,
                "total_views": 100,
                "total_unique_views": 80,
                "total_downloads": 40,
                "total_unique_downloads": 30,
                "records": [
                    {
                        "title": "ReproRehab Bootcamp Archive",
                        "doi": "10.5281/zenodo.25508211",
                        "version": "v1.0.0",
                        "publication_date": "2026-12-21",
                        "views": 100,
                        "unique_views": 80,
                        "downloads": 40,
                        "unique_downloads": 30,
                    }
                ],
            }
        return {
            "generated_at_utc": "2026-12-23T22:00:00+00:00",
            "github": {
                "organization": "reprorehab",
                "total_repositories": 2,
                "public_repositories": 2,
                "private_repositories": 0,
                "active_public_repositories": 1,
                "archived_public_repositories": 1,
                "total_stars": 12,
                "total_forks": 5,
                "total_open_issues": 3,
                "repositories": [
                    {
                        "name": "bootcamp-archive",
                        "is_private": False,
                        "is_archived": False,
                        "stars": 7,
                        "forks": 3,
                        "open_issues": 1,
                        "license_identifier": "CC-BY-4.0",
                        "pushed_at": "2026-12-21T00:00:00Z",
                        "url": "https://github.com/reprorehab/bootcamp-archive",
                    },
                    {
                        "name": "2024-pod1",
                        "is_private": False,
                        "is_archived": True,
                        "stars": 5,
                        "forks": 2,
                        "open_issues": 2,
                        "license_identifier": "CC-BY-4.0",
                        "pushed_at": "2026-12-22T00:00:00Z",
                        "url": "https://github.com/reprorehab/2024-pod1",
                    },
                ],
            },
            "zenodo": zenodo_metrics,
        }

    def test_format_markdown_report_includes_github_and_zenodo(self) -> None:
        snapshot = self.create_sample_snapshot(should_include_zenodo=True)
        markdown_text = format_markdown_report(snapshot)
        self.assertIn("ReproRehab NIH R25 Impact Metrics", markdown_text)
        self.assertIn("R25HD105583", markdown_text)
        self.assertIn("10.5281/zenodo.25508211", markdown_text)
        self.assertIn("bootcamp-archive", markdown_text)

    def test_format_markdown_report_handles_skipped_zenodo(self) -> None:
        snapshot = self.create_sample_snapshot(should_include_zenodo=False)
        markdown_text = format_markdown_report(snapshot)
        self.assertIn("Skipped", markdown_text)

    def test_write_csv_and_json_outputs(self) -> None:
        snapshot = self.create_sample_snapshot(should_include_zenodo=True)
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            csv_path = output_directory / "summary.csv"
            json_path = output_directory / "snapshot.json"

            write_csv_summary(snapshot, csv_path)
            write_json_snapshot(snapshot, json_path)

            with csv_path.open("r", encoding="utf-8", newline="") as csv_file:
                rows = list(csv.DictReader(csv_file))
            self.assertEqual(len(rows), EXPECTED_CSV_DATA_ROWS)
            self.assertEqual(rows[0]["name"], "bootcamp-archive")

            loaded_snapshot = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(loaded_snapshot["github"]["total_stars"], EXPECTED_GITHUB_TOTAL_STARS)

    def test_collect_and_write_metrics_skips_zenodo_when_requested(self) -> None:
        mock_session = MagicMock()
        mock_session.get.return_value = create_mock_response(
            [
                {
                    "name": "reprorehab.github.io",
                    "private": False,
                    "archived": False,
                    "stargazers_count": 1,
                    "forks_count": 0,
                    "open_issues_count": 0,
                    "html_url": "https://github.com/reprorehab/reprorehab.github.io",
                    "pushed_at": "2026-12-23T00:00:00Z",
                    "license": {"spdx_id": "CC-BY-4.0"},
                }
            ]
        )

        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            snapshot = collect_and_write_metrics(
                organization_name="reprorehab",
                community_identifier="reprorehab",
                output_directory=output_directory,
                should_skip_zenodo=True,
                session=mock_session,
            )

            self.assertIsNone(snapshot["zenodo"])
            self.assertTrue((output_directory / "impact_metrics.json").exists())
            self.assertTrue((output_directory / "impact_metrics_summary.md").exists())
            self.assertTrue((output_directory / "github_repositories.csv").exists())

    def test_parse_command_line_arguments_supports_skip_zenodo(self) -> None:
        arguments = parse_command_line_arguments(
            ["--output-directory", "custom-reports", "--skip-zenodo"]
        )
        self.assertEqual(arguments.output_directory, Path("custom-reports"))
        self.assertTrue(arguments.skip_zenodo)


if __name__ == "__main__":
    unittest.main()
