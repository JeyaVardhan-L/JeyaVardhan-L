# Editing the profile

Everything on the page comes from `build/profile.json`. To change something:

```
pip install fonttools pillow
python build/build.py
git add . && git commit -m "Update profile" && git push
```

Never edit `README.md` or `assets/` by hand. The build rewrites them.

## What you can change

- **Hero:** the banner is `launch`, a pixel-art rocket launch under a blue-hour sky and full moon (`launch_squares`, the same scene in rounded squares, is also there). Under it, your avatar as a 40×40 grid of contribution squares (`avatar.square_crop` picks the area, in pixels), and `name_line` in Space Grotesk Bold (put `*stars*` around the word shown in blue). `typing` is the phrases after `$ now building`, and `meta` is the small line under it. The `name_grid` block-letter name is still in the code if you want it back.
- **Projects:** not in the README. Use GitHub's pinned repositories instead (profile page, "Customize your pins").
- **Strips:** each section opens with a pixel scene and its name set plainly over the left edge. `strips` picks them: the first is above Stack (`datacenter`), the second above Commit city (`skyline`). Other scenes in `build/build.py`: `orbit2`, `sat_drift`, `sat_hold`, `sat_station`, `servers_room`, `rack_close`, `rover_night`, `observatory`, `dishes`, `workbench`, `radar`.
- **Commit city:** built from your public contribution calendar. A GitHub Action rebuilds it every day, and whenever `build/` changes. You can also run it from the Actions tab ("Rebuild commit city").
- **Stack:** `stack` is a list of tools, each with a `label`, a Simple Icons `icon` slug and a `color`. Logo files live in `build/icons/` (from simple-icons@13.21.0, CC0); download a new one with `curl -o build/icons/<slug>.svg https://cdn.jsdelivr.net/npm/simple-icons@13.21.0/icons/<slug>.svg`. Logos sit directly on the page, with no tiles.
- **Colours:** the `C` table at the top of `build/build.py`. Tag colours are `blue`, `green`, `purple`, `orange` and `gray`, taken from GitHub's own palette.

To preview locally, run `python -m http.server` in this folder and open `http://localhost:8000/build/preview.html`.

## Why SVG

GitHub removes CSS, scripts and web fonts from READMEs, but it shows SVG images, and an SVG can carry its own fonts and animations. The motion is plain CSS, so the files stay small. Visitors who have turned on reduced motion in their system settings see everything still.

## Keeping it clean

The page follows [kill-ai-slop](https://github.com/yetone/kill-ai-slop): no section numbers, no labels that repeat their heading, no graph-paper textures, small text in Space Grotesk sentence case, and mono only for the terminal line.

## Theme

`"theme"` in `build/profile.json` picks the look:

- `auto`: 1-bit Mac for visitors who use GitHub in dark mode, ink on paper for visitors in light mode. Both image sets live in `assets/dark/` and `assets/light/`.
- `mono`: 1-bit Mac for everyone.
- `paper`: ink on paper for everyone.

To switch without touching any files: open the repo's **Actions** tab, choose **Switch theme**, click **Run workflow**, pick one, and run it. It rebuilds every image and commits. The daily commit-city rebuild follows whatever theme is set.
