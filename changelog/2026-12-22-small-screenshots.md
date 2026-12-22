# Smaller screenshots in the repository

Date: 2026-12-22. Pushed to `main` without a pull request, by an instruction of the owner.

## What changes for the developer

- 19 PNG screenshots in `production/qa/evidence/` are WebP files now (quality 85, at most 1920 px on the long side). The names are the same, with the ending `.webp`.
- `AGENTS.md`, section 5.7: a new screenshot is a WebP or JPEG file of at most 300 KB.

## Measurements

| `production/qa/evidence/` | Before | After |
|---|---|---|
| Size | 42.05 MB | 2.85 MB |
| Largest file | 4.88 MB | 0.25 MB |

## Screenshots

No screenshots: the change is not visible.

## Known limits

- The history keeps the old PNG files: the repository itself does not get smaller, it grows more slowly.
- 14 files `town-*.png` in the same directory are not images: each holds only the path of a temporary file (81 bytes). They did not change.
