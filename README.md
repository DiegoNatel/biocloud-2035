# BioCloud: a 2035 company concept

A fictional company website made for Norte Ventures' Compass case study (December 2026).
BioCloud, founded in November 2034 and launched publicly in September 2035 after operating in stealth, supplies molecular storage infrastructure to cloud providers. Its 2035 thesis is lower total storage cost, higher usable density and lower net energy demand, enabled by industrial DNA synthesis, sequencing and hybrid electronic caching. The truck-to-teaspoon film illustrates research-level media density, not a complete system footprint.

## Open it

Open `site/index.html` through a web server (the hero loads its frames over HTTP). It needs an
internet connection, because the fonts and the smooth scrolling load from public CDNs.

| File | What it is |
|---|---|
| `site/index.html` | Homepage: scroll-scrubbed hero film (canvas image sequence, GSAP ScrollTrigger, Lenis), the 1-exabyte photo comparison, problem and solution |
| `site/frames/` | The hero film: 420 pre-rendered WebP frames (`desktop/` 1600×900, `mobile/` 720×1280 portrait cut for phones) |
| `render/` | Blender scripts that build and render the film: `build_scene.py` (procedural truck, yard, x-ray look, DNA helix, teaspoon), `render_frames.py`, `test.ps1` |
| `site/about.html` | About page: story, platform, leaders, founding and seed funding, technology history, customer segments |
| `archive/` | Earlier versions, kept for reference |

## Credits

- Hero film: modelled and rendered from scratch in Blender 5.3 (Cycles); no third-party models or textures. Rebuild with
  `blender -b --factory-startup -P render/build_scene.py`, then
  `blender -b render/hero.blend -P render/render_frames.py -- --range 0 419 --out site/frames/desktop`
  (add `--mobile --out site/frames/mobile` for the portrait cut).
- Truck photo: Sergei Skrynnik on Pexels (Pexels licence).
- DNA storage photo: Tara Brown Photography / University of Washington, used with credit for a non-commercial case study.
- Fonts: Schibsted Grotesk, IBM Plex, Inter, Inter Tight and Geist Mono from Google Fonts.
- Research notes and scenario assumptions are retained in `SOURCES.md`, outside the website.
- Shared public-page typography is defined in `site/typography.css` (Inter and Geist Mono).

BioCloud, its products, leaders, funding, post-2026 history and 2035 figures are fictional: a scenario, not a forecast. The site narrates events from September 2035. See `SOURCES.md` for the explicitly hypothetical write/read-cost extrapolations and historical sources.
