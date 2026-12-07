# brewstore-repo

Catalogue for [brewstore](https://github.com/HerXayah/brewstore).

```text
packages/<name>/manifest.json   one source package per file
catalog.json                    generated client catalogue
scripts/                        generators and maintenance tools
docs/CATALOG.md                 field, template and limit reference
```

Brewstore reads `catalog.json`. It is generated automatically from the source
manifests in `packages/<name>/manifest.json` and contains the resolved release
tag, asset name, download URL, SHA-256 and optional size for every package.
Clients do not call the GitHub API to resolve catalogue releases.

Do not edit or commit `catalog.json` by hand — the workflow regenerates it
automatically after merge.

## Adding a package

Create `packages/<name>/manifest.json` with a normal `packages` array containing
one entry:

```json
{
  "packages": [
    {
      "name": "example-homebrew",
      "title": "Example Homebrew",
      "author": "Example Author",
      "description": "A short description.",
      "icon": "https://example.com/icon.png",
      "url": "https://github.com/example/example-homebrew",
      "release": "latest",
      "assetTemplate": "{release_tag}.zip",
      "stripPrefixTemplate": "{asset_stem}/"
    }
  ]
}
```

Required fields are `name` and `url`. Validate your manifest locally before
opening a PR:

```bash
python3 scripts/build_catalog.py --validate-only
```

Only commit your `packages/<name>/manifest.json` file in your PR. Do **not**
commit `catalog.json` — the `.github/workflows/catalog.yml` workflow validates
your PR automatically and regenerates `catalog.json` once merged to `main` (and
on an eight-hour schedule).

## Release metadata

The source manifest provides hints; `catalog.json` receives the resolved values:

```json
"version": "v1.2.3",
"published": 1763425249,
"sha256": "<64 hex characters>",
"asset": "optional-asset-name.zip"
```

`sha256` is the SHA-256 of the exact release asset brewstore downloads.
`published` is the release publication time in Unix seconds, used by the
**Updated newest** sort.

Use templates for asset names or archive prefixes that follow the release:

```json
"assetTemplate": "{release_tag}.zip",
"stripPrefixTemplate": "{asset_stem}/bundle/"
```

`build_catalog.py` prefers `assetTemplate` / `stripPrefixTemplate` when present
and falls back to `asset` / `stripPrefix`.

`release: latest` follows the newest stable release with a matching asset. A
pinned value such as `"release": "v1.2.3"` only changes when a bump PR is
reviewed and merged. Set `"prerelease": true` to allow prereleases, and
`"rehash": true` to force a fresh asset download during hashing.

See [docs/CATALOG.md](docs/CATALOG.md) for templates, client limits, sensitive
targets and the output contract.

## Other package fields

- `extractOnly`: install only these archive paths (after `stripPrefix`), e.g.
  `["example.nro", "romfs/"]`; a trailing `/` takes a whole folder.
- `provides` with `"target": "sdmc:/kaihen/lib"`: a shared library package for
  kaiHEN's dynamic linking (see `drako3d`, `sdl3`). Apps don't declare their
  libraries; brewstore reads the NRO and installs what it needs.
- `system`: reserved for kaiHEN's own packages (`kaihen-libs`, `kaihen`,
  `okaihen`). These update only the SD card; the PC launcher copies its own
  kaiHEN on every run.

`hbmenu` (custom) and `hbmenu-official` (the stock ounce-hbmenu from the
latest kaiHEN release) both install `sdmc:/hbmenu.nro`.

[packages.example.json](packages.example.json) shows every field with a
comment.

## Install layout

Default target:

```text
sdmc:/brewstore/apps/<package>/
```

Manifests should omit `target` unless the app requires a specific path. Use an
explicit target only for apps that hardcode one:

```json
"target": "sdmc:/switch"
```

or, for root-drop packages:

```json
"target": "sdmc:/"
```

Root targets are exceptions and must have a `marker` or a single-file asset.
Apps that write to the SD root should be avoided unless unavoidable. Sensitive
system targets require `"allowUnsafeTarget": true` and are a maintainer
decision.

### Schemas: files in several places

When one archive has to put files in different places (an app in
`sdmc:/switch/`, a plugin in `sdmc:/kaihen/plugins/`), describe the layout in a
schema instead of setting `target`. The builder gives every package an
**APPID**, once, and keeps it in `appids.json`. Nobody edits that file;
the PR check fails if an APPID is changed or removed. A schema is
`schemas/<APPID>.json`, and the manifest names it with `"schema": "<APPID>"`.

1. Add the package's manifest (no `target`) and run
   `python3 scripts/build_catalog.py --assign-appids`, or let CI do it after
   merge. Look up the APPID in `appids.json`.
2. Write `schemas/<APPID>.json`. Each `from` is an archive path (after
   `stripPrefix`); a folder (ending in `/`) goes to a folder:

   ```json
   {
     "files": [
       {"from": "programs/libinject-manager.nro",
        "to": "sdmc:/switch/libinject-manager/libinject-manager.nro"},
       {"from": "libinject/", "to": "sdmc:/kaihen/libinject/"},
       {"from": "plugins/", "to": "sdmc:/kaihen/plugins/"},
       {"from": "modules/", "to": "sdmc:/kaihen/modules/"}
     ]
   }
   ```

3. Add `"schema": "<APPID>"` and a `marker` that the schema installs to the
   manifest (see `packages/libinject`).

Destinations can be under `sdmc:/switch/<path>`, `sdmc:/kaihen/plugins/`,
`sdmc:/kaihen/modules/` or the package's own `sdmc:/kaihen/<package>/`. At
most 8 entries; archive entries no entry names are skipped. A schema package
can't use `target`, `extractOnly`, `provides` or `system`. Brewstore 1.4.1 or
later installs schema packages; uninstalling removes exactly the files it
wrote.

GitLab project URLs are also supported for release resolution:

```json
"url": "https://gitlab.com/Azkali/moonlight-nx2",
"release": "latest"
```

GitLab release assets use the same `asset` hint rules as GitHub.

## Homebrew path guide

This applies to any Switch 2 homebrew, not just brewstore.

Avoid hardcoding absolute paths such as:

```text
sdmc:/switch
sdmc:/retroarch
sdmc:/config
```

Resolve one **app root** and build every other path from it.

Recommended per-app layout:

```text
sdmc:/switch/<app>/
  <app>.nro
  data/
  config/
  saves/
  logs/
  cache/
```

or the same shape under `/switch2/<app>/` if that becomes the convention.

Example:

```c
char root[PATH_MAX];
fill_pathname_basedir(root, argv[0], sizeof(root));

char config[PATH_MAX];
char saves[PATH_MAX];
fill_pathname_join(config, root, "config", sizeof(config));
fill_pathname_join(saves, root, "saves", sizeof(saves));
```

Rules:

- The app root is the directory containing the NRO, or a parent chosen by the
  launcher.
- Put data, config, saves, logs, and caches under that root.
- Never write directly to `sdmc:/`, `sdmc:/switch`, or another app's folder.
- Do not rely on symlinks; FAT32 and exFAT do not support them.
- If a fixed path is unavoidable, read it from a config file or environment
  variable instead of compiling it in.
- Keep a legacy fallback when changing layouts so existing users do not lose
  saves or config.
- Separate package files from user files so uninstall can remove only what it
  installed.

This lets the same build work from `/switch`, `/brewstore/apps`, `/switch2`,
or a future launcher layout without recompiling.
