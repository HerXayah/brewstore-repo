# Brewstore catalogue

Brewstore reads one generated catalogue, `catalog.json`, instead of resolving
releases on the console.

## Source manifests

Contributors edit `packages/<name>/manifest.json`. Each file has a `packages`
array with one entry.

Required fields: `name`, `url`.
Common optional fields:

| Field | Meaning |
|---|---|
| `title`, `author`, `description`, `icon` | Shop card metadata. `icon` must be HTTPS. |
| `category` | Store category: `uti`, `app`, `game` (games, ports and recomps) or `sys` (kaiHEN, libraries, plugins). Defaults to `sys` for `system`/`provides` packages, otherwise `app`. |
| `version` | Displayed/installed-version hint; the build replaces it with the resolved release version. |
| `release` | `latest` (default) auto-updates; any other value pins that tag. |
| `asset` | Static asset filename or suffix hint (also supports templates). Without `asset` or `assetTemplate`, the build takes the release's first `.nro`, else its first archive. |
| `assetTemplate` | Asset filename template preferred over `asset`: `{release_tag}`, `{tag}`, `{version}`. |
| `stripPrefix` | Static archive prefix to strip (also supports templates). |
| `stripPrefixTemplate` | Archive prefix template preferred over `stripPrefix`; also supports `{asset}` and `{asset_stem}`. |
| `target` | Fixed install path. Omit to use the user's Default install path. |
| `marker` | File that proves the package is installed. |
| `sha256` | Source hint only; `catalog.json` receives the resolved hash. |
| `published` | Source hint; refreshed by the build. |
| `shortcut` | Create an hbmenu shortcut. |
| `prerelease` | Set `true` to allow prereleases for this package. |
| `releasePrefix` | Only consider releases whose tag starts with this prefix, for repos that publish several builds (e.g. `nx-switch2-`). |
| `rehash` | Force the build to download/hash the asset instead of reusing a previous hash. |
| `allowUnsafeTarget` | Maintainer-only opt-in for sensitive targets. |
| `branch` | README fallback branch. |
| `extractOnly` | Archive paths (after `stripPrefix`) to install; everything else in the archive is skipped. A path ending in `/` takes that folder. |
| `system` | Only for kaiHEN's own packages (`kaihen-libs`, `kaihen`, `kaihen-bootstrap`, `okaihen`); see [kaiHEN's libraries](#kaihens-libraries). |
| `provides` | Library packages only: the shared libraries (`libfoo.so.1`) the package installs into `sdmc:/kaihen/lib`. See [Library packages](#library-packages). |
| `schema` | Package's 16-hex APPID referencing `schemas/<APPID>.json` for multi-path `files` layouts and/or APPID `depends` (installed/updated to latest alongside the package). |

### Templates

Use template fields for asset names or archive prefixes that change per release:

```json
"assetTemplate": "{release_tag}.zip",
"stripPrefixTemplate": "{asset_stem}/bundle/"
```

`build_catalog.py` prefers `assetTemplate` / `stripPrefixTemplate` over `asset`
/ `stripPrefix`.

`release_tag` is the upstream tag (`v1.2.3`), `version` is that tag without a
leading `v` before a digit (`1.2.3`), `asset` is the resolved asset
filename and `asset_stem` is that filename without its final extension.

### Pinned releases

`release: latest` (or no `release`) follows the newest stable release with a
matching asset.

`release: v1.2.3` pins that tag. Pinned packages do **not** auto-update in
`build_catalog.py`; they only change when a maintainer edits the manifest.
There is no automated bump flow: prefer `release: latest` unless a package
must stay on an older build.

## Client limits

The generator enforces the same limits as the client:

| Field | Rule |
|---|---|
| `name` | `[A-Za-z0-9][A-Za-z0-9._-]{0,62}`, unique case-insensitively |
| `title` | 95 chars |
| `author` | 63 chars |
| `description` | 511 chars |
| `icon` | optional HTTPS, 511 chars |
| `url` | HTTPS, 511 chars |
| `version` | 31 chars |
| `release_tag` | 63 chars |
| `asset` | plain filename, 127 chars |
| `download_url` | HTTPS, 1023 chars |
| `sha256` | required, 64 lowercase hex |
| `size` | optional non-negative integer |
| `published` | integer epoch |
| `target` | `sdmc:/`, `sdmc:/switch`, `sdmc:/switch/<path>`, `sdmc:/kaihen/lib` (library packages only) or `sdmc:/kaihen` or `sdmc:/kaihen/bin` (system packages only), 255 chars |
| `extractOnly` | 1 to 8 relative paths, no `..`, 127 chars each |
| `provides` | 1 to 8 distinct names like `libfoo.so.1`, 63 chars each, unique across the catalogue; only with target `sdmc:/kaihen/lib` (or `system: true`) |
| `marker` | `sdmc:/...`, not root, 511 chars |
| `stripPrefix` | relative, no `..`, 127 chars |
| `category` | one of `uti`, `app`, `game`, `sys` |
| `depends` | 1 to 8 distinct 16-hex APPIDs (from `schemas/<APPID>.json`), not self |

Catalogue files are capped at 1 MiB by the client.

## Library packages

Dynamically linked homebrew names its shared libraries in the NRO
(`DT_NEEDED`). kaiHEN's loader looks for each one in the program's folder, then
in `sdmc:/kaihen/lib`. kaiHEN's release already puts its own libraries there
(`libounce.so.1`, `libstdc++.so.6` and OunceVK's Vulkan/GL set) and lists them
in `sdmc:/kaihen/system.json`; those belong to kaiHEN and no package may
provide them.

Any other shared library is a library package:

```json
{
  "name": "drako3d",
  "url": "https://github.com/ouncebrew/drako3d",
  "asset": "libdrako3d.so.1",
  "target": "sdmc:/kaihen/lib",
  "marker": "sdmc:/kaihen/lib/libdrako3d.so.1",
  "provides": ["libdrako3d.so.1"]
}
```

The asset is either one library file whose name is in `provides`, or an
archive extracted into `sdmc:/kaihen/lib` (use `stripPrefix` for a
`kaihen/lib/` folder inside it).

### kaiHEN's libraries

`kaihen-libs` keeps kaiHEN's own libraries current from kaiHEN's latest
release: it downloads the release's zip and, with `stripPrefix`
`sdcard/kaihen/` and `extractOnly` `["lib/", "system.json"]`, installs only
`sdmc:/kaihen/lib` and `sdmc:/kaihen/system.json`.

kaiHEN's own packages have `system: true` (maintainer-only), which lets them
write the files `system.json` lists. The builder requires system packages to
target `sdmc:/`, `sdmc:/kaihen` or `sdmc:/kaihen/bin` and always specify
`extractOnly`. Brewstore never removes a system package.

| Package | Installs |
|---|---|
| `kaihen-libs` | `sdmc:/kaihen/lib` and `sdmc:/kaihen/system.json` |
| `kaihen` | kaiHEN's `sdcard/` minus `hbmenu.nro`: `kaihen/bin/`, `kaihen/lib/`, `system.json`, OunceShell |
| `kaihen-bootstrap` | `bootstrap.bin` from the root of kaiHEN's zip into `sdmc:/kaihen/bin` |
| `okaihen-bootstrap` | okaiHEN's own `bootstrap.bin` from the root of its zip into `sdmc:/kaihen/bin` |
| `okaihen` | okaiHEN's `ro/`, `hen/`, `attach/` and `creport/` into `sdmc:/kaihen/bin`, plus okaiHEN's bootstrap through its `okaihen-bootstrap` dependency |
| `hbmenu-official` | only `sdmc:/hbmenu.nro` from kaiHEN's zip (the stock ounce-hbmenu); not a system package |

The four packages that follow kaiHEN's releases set no `asset` or
`assetTemplate`: the zip's name has changed between releases
(`kaiHEN-20261201.1.zip`, `kaihen_1_0_0.zip`), and it is the only zip in each.

Autoloaders that start kaiHEN from the SD card read
`/kaihen/bin/bootstrap.bin`. kaiHEN 1.0.0 has that file at the zip's root,
outside the `sdcard/` that `kaihen` takes, so `kaihen-bootstrap` installs it and
`kaihen`'s schema depends on it; okaiHEN's bootstrap differs from the official
one, so `okaihen`'s schema depends on `okaihen-bootstrap` instead.
`kaihen-bootstrap` has no `marker` on purpose:
a release that has the file only in `sdcard/kaihen/bin/` then still installs,
with `kaihen` bringing the file, and `kaihen-bootstrap` can be dropped.

These only update the SD card. The PC launcher reads its own `bootstrap.bin`
and copies its own kaiHEN to the SD card on every run, so the launcher's kaiHEN
folder must be updated too. Brewstore shows a warning
before installing `kaihen` or `okaihen` that the user can mute.

`hbmenu-official` and a custom hbmenu package both use the marker
`sdmc:/hbmenu.nro`, so either one shows as installed and installing one
replaces the other.

Apps do not declare their libraries: after installing an app, brewstore reads
its NRO and installs every missing library that a catalogue package
`provides`. It records which libraries each installed package uses, keeps a
library while any installed package still uses it, and removes a library that
it installed as a dependency together with the last package that used it.
Brewstore versions before library support skip these packages.

## Sensitive targets

`target: sdmc:/` and targets under `sdmc:/atmosphere`, `sdmc:/bootloader` or
`sdmc:/config/sys-` are rejected unless the manifest has:

```json
"allowUnsafeTarget": true
```

This is a maintainer decision. Root-target packages also need a `marker`.

## Building

```bash
# Offline manifest validation
python3 scripts/build_catalog.py --validate-only

# Resolve releases and write catalog.json. GITHUB_TOKEN is strongly recommended;
# without it the GitHub API allows only 60 requests/hour.
GITHUB_TOKEN=... python3 scripts/build_catalog.py

# Check without writing
python3 scripts/build_catalog.py --check

# Resolve only selected packages, keeping every other source entry unchanged
python3 scripts/build_catalog.py --only openrac,starship
```

`--strict` fails on any package that could not be resolved. Scheduled/manual
catalogue builds do **not** use `--strict`; pull requests do.

## Output contract

`catalog.json` contains:

```json
{
  "schema_version": 1,
  "count": 66,
  "packages": [
    {
      "name": "foo",
      "url": "https://github.com/owner/repo",
      "version": "v1.0.0",
      "release_tag": "v1.0.0",
      "asset": "foo.nro",
      "download_url": "https://github.com/.../foo.nro",
      "sha256": "<64 lowercase hex>",
      "size": 123456,
      "target": "sdmc:/switch/foo"
    }
  ]
}
```

A package is installable only when it has `download_url`, a valid `sha256` and
`release_tag`. `count` must equal the number of package entries. Output is
sorted by case-insensitive `name`.
