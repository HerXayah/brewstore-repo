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
      "category": "app",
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
pinned value such as `"release": "v1.2.3"` stays there until a maintainer
edits the manifest; prefer `latest` unless a package must stay on an older
build. Set `"prerelease": true` to allow prereleases, and
`"rehash": true` to force a fresh asset download during hashing.

See [docs/CATALOG.md](docs/CATALOG.md) for templates, client limits, sensitive
targets and the output contract.

## Other package fields

- `category`: store category shown in brewstore's X menu:
  - `uti` — utilities (save managers, dumpers, transfer tools, menus, forwarders)
  - `app` — general applications, media players, browsers, emulators
  - `game` — games, ports, recompilations and decompilations
  - `sys` — kaiHEN/okaiHEN, shared libraries, plugins and overlays
  Defaults to `sys` for `system`/`provides` packages, otherwise `app`.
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

[packages.example.json](examples/packages.example.json) shows every field with a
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

### Schemas: install layouts and APPID dependencies

Prefer a schema (`schemas/<APPID>.json`) over `target: "sdmc:/"` or multi-path
installs, and use it whenever a package declares APPID dependencies. The builder
gives every package a permanent 16-hex **APPID** in `appids.json`. Nobody edits
`appids.json` by hand; the PR check fails if an APPID is changed or removed. A
schema lives at `schemas/<APPID>.json` and the manifest references it with
`"schema": "<APPID>"`.

#### Schema format (`schemas/<APPID>.json`)

A schema is a JSON object with `"files"`, `"depends"`, or both (no other keys;
see [schema.example.json](examples/schema.example.json)):

```json
{
  "files": [
    {
      "from": "programs/libinject-manager.nro",
      "to": "sdmc:/switch/libinject-manager/libinject-manager.nro"
    },
    {
      "from": "libinject/",
      "to": "sdmc:/kaihen/libinject/"
    },
    {
      "from": "plugins/",
      "to": "sdmc:/kaihen/plugins/"
    },
    {
      "from": "modules/",
      "to": "sdmc:/kaihen/modules/"
    }
  ],
  "depends": [
    "79b6a61347dc7059",
    "0494f218b68bc51b"
  ]
}
```

- **`files`** (1 to 8 entries):
  - Each `from` is a relative archive path after `stripPrefix` (or the asset
    filename itself for a single non-archive asset).
  - A folder must end in `/` in both `from` and `to`; a file must not end in
    `/` in either.
  - Allowed `to` destinations:
    - `sdmc:/switch/<path>`
    - `sdmc:/kaihen/plugins/...`
    - `sdmc:/kaihen/modules/...`
    - `sdmc:/kaihen/programs/...`
    - `sdmc:/kaihen/contents/<program id>/...` (a program's LayeredFS folder;
      the program id is 16 hex digits, e.g. Chlorine's `creport` override)
    - `sdmc:/kaihen/<package>/...` (own folder, not one of kaiHEN's reserved
      folders: `bin`, `lib`, `config`, `logs`, `plugins`, `modules`, `programs`)
  - Archive entries not matched by any rule are skipped.
  - A schema with `files` cannot set `target`, `extractOnly`, `provides` or
    `system`, and the manifest must set a `marker` that one of the `files`
    rules installs.
- **`depends`** (1 to 8 distinct 16-hex APPIDs from `appids.json`, never self):
  - May be used with or without `files` (for example, `okaihen` uses a
    `depends`-only schema at `schemas/908c53797005b064.json` alongside its
    `system: true` manifest).
  - When brewstore installs the package, it installs or updates to the latest
    version each listed APPID dependency.

#### Migrating an existing package from `target` to `schema`

1. Look up the package's APPID in `appids.json` (if it's a brand-new package,
   run `python3 scripts/build_catalog.py --assign-appids`).
2. Inspect the actual release archive/asset to get exact paths after
   `stripPrefix` — never guess archive paths.
3. Create `schemas/<APPID>.json` with `files` (and `depends` if needed).
4. In `packages/<name>/manifest.json`:
   - Remove `target` and `allowUnsafeTarget` (if `files` is used).
   - Add `"schema": "<APPID>"`.
   - Ensure `marker` matches a file installed by `files`.
5. Validate locally:
   ```bash
   python3 scripts/build_catalog.py --validate-only
   python3 -m unittest discover -s tests
   ```

Real examples in this repo:
- Multi-path archive layout: `packages/libinject/manifest.json` + `schemas/5d524daa9ecd013e.json`
- Plugin + NRO archive: `packages/nup-loader/manifest.json` + `schemas/ebc77bd3ac41ca9b.json`
- `depends`-only schema (with `system: true`): `packages/okaihen/manifest.json` + `schemas/908c53797005b064.json`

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
