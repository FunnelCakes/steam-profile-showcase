# Steam Profile Showcase

[![MITNC-1.0 - No Claude](https://img.shields.io/badge/MITNC--1.0-No%20Claude-red.svg)](LICENSE)

[中文](README.md) · [Skill instructions](SKILL.md) · [MITNC-1.0](LICENSE)

Build Steam profile artwork from an image, match it to a Points Shop background, and inspect the composition before publishing. Use the Python tools directly or let Codex plan the layout from an image or theme.

![Local simulation of an orbital poster on a star field. Curves cross both edges of the central artwork.](docs/orbit-preview.png)

The screenshot uses a synthetic test pattern. Follow the arcs across the edges to check alignment. The scripts never sign in, spend points, upload artwork or change your profile.

## Run the demo

Start with a virtual environment. Python 3.12 or 3.13 is a good choice for a new setup.

```sh
git clone https://github.com/FunnelCakes/steam-profile-showcase.git
cd steam-profile-showcase
python -m venv .venv
```

Activate it with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in a POSIX shell. If needed, use `python3` to create the environment.

```sh
python -m pip install -r requirements.txt
python examples/demo.py --out out/orbit
python scripts/verify.py out/orbit/recipe.json out/orbit/review
python examples/demo.py --out out/motion --split --animated
```

Open `out/orbit/review/preview.html` for a single PNG or `out/motion/review/preview.html` for a pair of looping GIFs. Both demos work offline after dependency setup. The preview UI and detailed guides are in Chinese. Use **原大 100%** for actual pixels and **模拟限高 630** to model a possible height constraint. Each run requires a fresh destination.

## Use with Codex

Place the repository at `~/.agents/skills/steam-profile-showcase/` for personal use, or in `.agents/skills/steam-profile-showcase/` within a project. [Codex skill discovery](https://developers.openai.com/codex/skills/) expects `SKILL.md` inside that folder. Tell Codex which Python environment has the dependencies.

> $steam-profile-showcase Use my attached landscape image. Keep the subject in proportion, compare three Points Shop backgrounds, and show a full-page preview before making any changes.

When given a theme, a web-enabled assistant can first source a suitable image and check its provenance. When given only a background, the assistant asks for a subject. Each revised design needs fresh approval before deployment. Publishing, purchases and claims of authorship require their own checks.

## Build your own

1. **Compare backgrounds.** Put your image in `out/job/subject.png`. The first two commands contact Steam. The third runs locally.

   ```sh
   python scripts/catalog.py scan out/job/catalog.json
   python scripts/catalog.py fetch out/job/catalog.json --kind thumb --limit 48
   python scripts/rank.py out/job/subject.png out/job/catalog.json --out out/job/shortlist --top 12
   ```

   Inspect `contact.jpg` and `ranked.json` in the shortlist. Scanning covers the public catalog. Only cached media receive visual scores. Check availability and cost separately in the [Points Shop](https://store.steampowered.com/points/shop/c/backgrounds). Fetch a selected full-size asset with `--kind image --ids ID` or `--kind video --ids ID`, replacing `ID` with its reward ID.

2. **Measure the artwork slot.** The default featured width is 630 px. For a split layout, one 615 px canvas yields a 506 px main image, a 9 px skipped strip and a 100 px side image. All are adjustable. The optional [read-only measurement script](scripts/measure.js) reports desktop geometry. Set `origin` to the artwork's position relative to the painted background in CSS pixels.

3. **Render.** For a static example, save the chosen image as `out/job/background.jpg` and this recipe as `out/job/v01.json`. Paths are relative to the recipe.

   ```json
   {
     "image": "subject.png",
     "background": "background.jpg",
     "layout": "featured",
     "mode": "static",
     "origin": [495, 256],
     "height": 900,
     "layers": [{"fit": "contain", "feather": 24}]
   }
   ```

   ```sh
   python scripts/render.py out/job/v01.json --out out/job/v01
   python scripts/verify.py out/job/v01.json out/job/v01
   ```

4. **Review the final files.** Open `preview.html` and inspect `main.png` or `main.gif`, plus `right` for split layouts. Save the review ID. Add `--expected ID` to the verification command to check the exact version. Verification checks file integrity, not authorship or user consent. Keep recipes and reviews private. HTML embeds full media, and file metadata or local paths may reveal personal information.

## Limits and tests

Steam may resize artwork. A 630 × 944 file fitted into a 630 px height can appear around 420 × 630. Verify the actual visitor view. Video backgrounds and GIFs start independently. Use the preview timeline to check different offsets. Panel styling depends on the equipped theme.

Run `python -m unittest discover -s tests -v` to check split alignment, frame timing, version integrity and ranking offline. See the [rendering reference](references/render.md) for masks, typography, animation and file budgets. The [Sakiko case study](references/sakiko.md) documents a custom workflow. Original art, third-party fonts and Steam backgrounds are excluded.

This independent project is licensed under [MITNC-1.0](LICENSE). Third-party media and trademarks belong to their respective owners. The project is not affiliated with Valve.
