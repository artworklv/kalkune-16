# tools/street

This folder makes the data of the detail layer from reference photos. The output is JSON in `data/detail/`.
The photos, the renders and the ledger stay in `<workspace>/.street/`, outside git. No pixel of a photo goes into a texture.

Short form of the runner in the commands below:

```sh
U="uv run --no-project --with anthropic --with pillow --with jsonschema --with shapely --with numpy python tools/street"
```

| Step | Command | Output |
| --- | --- | --- |
| 1. Blocks | `$U/route.py` | `data/detail/blocks.json`: zones in the order of the owner; house blocks, then field blocks. `status`, `pr`, `cost` survive a new run. |
| 2. Views | `$U/route.py --views z1-h01` | `.street/plan/z1-h01.json` |
| 3. Photos | `capture.js` in omp's eval (see the head of the file) | `.street/photos/`, `index.json` |
| 4. Survey | `$U/survey.py z1-h01` | `data/detail/spec/<bid>.json`, `data/detail/street/<i>_<j>.json` |
| 5. Fields | `$U/survey.py z1-f01 [--field N]` | `fields` of `data/detail/street/<i>_<j>.json` |
| 6. Plans | `$U/hero.py z1-h01` | `layout` in the spec of flats, public houses and works |
| 7. Objects | `$U/prop.py bus_stop z1-h01 "…"` | `blender/detail_props/<name>.py` |
| 8. Review | `$U/review.py z1-h01 --cameras`, `build_detail.py … --render DIR`, `$U/review.py z1-h01 --renders DIR` | corrected specs, `needs_review` |

Checks: `$U/schema.py` (all JSON files), `$U/prop.py --check FILE`, `uv run --no-project --with anthropic python -m unittest discover -s tools/street`.

## Rules

- Each request goes through `api.py`. It stops before the request with `BudgetExceeded` at $330 in total or $12 for one block. `K16_API_LIMIT` lowers the total for one run. `$U/api.py` prints the sums.
- The key is `ANTHROPIC_KEY` in `<workspace>/.env`. Do not print it.
- Capture only the planned views, one tab, at least 3 seconds between two loads. If Google shows a captcha or closes the access, stop. Then `survey.py <block> --rules` makes the specs from the map, the scan and the neighbours (`inferred: true`).
- Use the shared Chromium of the eval `browser` namespace (`app: "chromium"`). It draws with software GL: when a game page runs in it too, the page loads and screenshots time out. Then close that page, open a new tab and call `capture` again; it goes on where it stopped. Google gives no Street View of its own (HTTP 500 and "No Street View imagery available here") to a separate Chromium that says `HeadlessChrome`; do not disguise one.
- The date of the photos is September 2011 where Google has it, else the oldest one. The model describes the state of 2011.
- The laser scan wins against the photo when the height differs by more than 25 %.
- `fov` in the plan and in `index.json` is the vertical angle.
- The aerial picture of a field is the orthophoto 2010-2011 of LĢIA (open data, 0.5 m), sheets of 75 MB, stored in `.street/ortho/`.
