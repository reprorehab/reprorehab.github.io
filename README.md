# reprorehab.github.io

Central portal website for the **ReproRehab** GitHub Organization, built with [Quarto](https://quarto.org/) and deployed automatically to [https://reprorehab.github.io/](https://reprorehab.github.io/) via GitHub Actions.

## Pages

- [`index.qmd`](index.qmd) — Landing page, active 2026–2027 pods, and core program resources
- [`past-cohorts.qmd`](past-cohorts.qmd) — Archived cohorts directory (2022–2025)
- [`bootcamp-archive.qmd`](bootcamp-archive.qmd) — Overview and module links for `reprorehab/bootcamp-archive`
- [`ta-guide.qmd`](ta-guide.qmd) — TA publishing options, PR review checklist, and annual organizer playbook

## Updating the Site

Push changes on `main` to trigger `.github/workflows/publish.yml`, which renders the Quarto website and publishes it to GitHub Pages.

## License

Unless otherwise noted, content in this repository is licensed under [CC-BY-4.0](LICENSE).
