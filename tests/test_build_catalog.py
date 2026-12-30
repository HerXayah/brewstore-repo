import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import scripts.build_catalog as catalog


SHA_A = "a" * 64
SHA_B = "b" * 64


def package(name="foo", **extra):
    value = {
        "name": name,
        "title": name.title(),
        "url": "https://github.com/owner/repo",
        "asset": "foo.nro",
        "target": "sdmc:/switch/foo",
    }
    value.update(extra)
    return value


def release(tag, assets=None, *, draft=False, prerelease=False):
    return {
        "tag_name": tag,
        "draft": draft,
        "prerelease": prerelease,
        "assets": assets or [asset("foo.nro")],
        "published_at": "2026-11-20T00:00:00Z",
    }


def asset(name="foo.nro", *, digest=None, size=10):
    result = {
        "name": name,
        "browser_download_url": f"https://example.invalid/{name}",
        "url": f"https://example.invalid/{name}",
        "size": size,
    }
    if digest is not None:
        result["digest"] = "sha256:" + digest
    return result


def catalog_entry(name="foo", **extra):
    value = {
        "name": name,
        "url": "https://github.com/owner/repo",
        "asset": "foo.nro",
        "download_url": "https://example.invalid/foo.nro",
        "release_tag": "v1",
        "version": "v1",
        "sha256": SHA_A,
        "size": 10,
        "target": "sdmc:/switch/foo",
    }
    value.update(extra)
    return value


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.packages = self.root / "packages"
        self.packages.mkdir()
        self.output = self.root / "catalog.json"
        self.patches = [
            mock.patch.object(catalog, "ROOT", self.root),
            mock.patch.object(catalog, "PACKAGES_DIR", self.packages),
            mock.patch.object(catalog, "OUTPUT", self.output),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.temp.cleanup)
        catalog._RELEASE_CACHE.clear()

    def write_manifest(self, folder, packages):
        directory = self.packages / folder
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "manifest.json").write_text(
            json.dumps({"packages": packages}), encoding="utf-8"
        )

    def write_previous(self, packages):
        self.output.write_text(
            json.dumps({"schema_version": 1, "count": len(packages), "packages": packages}),
            encoding="utf-8",
        )


class ReleaseSelectionTests(Base):
    def test_drafts_and_prereleases_are_skipped(self):
        releases = [
            release("v3", draft=True),
            release("v2", prerelease=True),
            release("v1"),
        ]
        _, selected, tag, _, note = catalog.choose_release("github", releases, package())
        self.assertEqual(tag, "v1")
        self.assertEqual(selected["name"], "foo.nro")
        self.assertIsNone(note)

    def test_prerelease_opt_in(self):
        releases = [release("v2", prerelease=True), release("v1")]
        _, _, tag, _, _ = catalog.choose_release(
            "github", releases, package(prerelease=True)
        )
        self.assertEqual(tag, "v2")

    def test_non_newest_fallback_note(self):
        releases = [
            release("v2", assets=[asset("other.nro")]),
            release("v1", assets=[asset("foo.nro")]),
        ]
        _, _, tag, _, note = catalog.choose_release("github", releases, package())
        self.assertEqual(tag, "v1")
        self.assertIn("newest release has no matching asset", note)

    def test_no_hint_follows_renamed_zip(self):
        # kaiHEN's zip was renamed between releases; its packages set no hint.
        new = release("1.0.0", assets=[asset("kaihen_1_0_0.zip")])
        old = release("20261201.1", assets=[
            asset("libkaihen-20261201.1-1-any.pkg.tar.zst"),
            asset("libkaihen-20261201.1-1-any.pkg.tar.zst.sha256"),
            asset("kaiHEN-20261201.1.zip"),
        ])
        for releases, name in (([new, old], "kaihen_1_0_0.zip"), ([old], "kaiHEN-20261201.1.zip")):
            source = package()
            source.pop("asset", None)
            _, selected, _, _, note = catalog.choose_release("github", releases, source)
            self.assertEqual(selected["name"], name)
            self.assertIsNone(note)

    def test_release_prefix_filters_other_build_lines(self):
        releases = [
            release("nx-v2", assets=[asset("foo.nro")]),
            release("nx-switch2-v1", assets=[asset("foo.nro")]),
        ]
        _, _, tag, _, note = catalog.choose_release(
            "github", releases, package(releasePrefix="nx-switch2-")
        )
        self.assertEqual(tag, "nx-switch2-v1")
        self.assertIsNone(note)

    def test_commit_release_tag_normalized_to_short_version(self):
        tag = "build-" + "a" * 40
        _, _, resolved_tag, version, _ = catalog.choose_release(
            "github", [release(tag)], package()
        )
        self.assertEqual(resolved_tag, tag)
        self.assertEqual(version, "build-" + "a" * 7)
        catalog.validate_resolved_package(
            catalog_entry(release_tag=resolved_tag, version=version)
        )

    def test_template_fields_preferred(self):
        self.assertEqual(
            catalog.candidate_asset_hint(
                {"asset": "old.zip", "assetTemplate": "{release_tag}.zip"},
                "v2", "v2",
            ),
            "v2.zip",
        )
        self.assertEqual(
            catalog.resolved_strip_prefix(
                {"stripPrefix": "old/", "stripPrefixTemplate": "{asset_stem}/bundle/"},
                tag="v2", version="v2", asset_name="thing-v2.zip",
            ),
            "thing-v2/bundle/",
        )

    def test_version_template_drops_leading_v(self):
        hint = {"assetTemplate": "balatro-switch2-{version}.zip"}
        self.assertEqual(
            catalog.candidate_asset_hint(hint, "v1.0.0", "v1.0.0"),
            "balatro-switch2-1.0.0.zip",
        )
        self.assertEqual(
            catalog.candidate_asset_hint(hint, "1.2.0", "1.2.0"),
            "balatro-switch2-1.2.0.zip",
        )
        self.assertEqual(
            catalog.candidate_asset_hint({"assetTemplate": "{release_tag}.zip"}, "v2", "v2"),
            "v2.zip",
        )

    def test_openrac_template(self):
        self.assertEqual(
            catalog.candidate_asset_hint(
                {"asset": "{release_tag}.zip"}, "OpenRAC-Switch2-v0.3", "v0.3"
            ),
            "OpenRAC-Switch2-v0.3.zip",
        )
        self.assertEqual(
            catalog.resolved_strip_prefix(
                {"stripPrefix": "{asset_stem}/bundle/"},
                tag="OpenRAC-Switch2-v0.3",
                version="v0.3",
                asset_name="OpenRAC-Switch2-v0.3.zip",
            ),
            "OpenRAC-Switch2-v0.3/bundle/",
        )


class HashTests(Base):
    def test_digest_wins(self):
        selected = asset(digest=SHA_A)
        with mock.patch.object(catalog, "sidecar_sha256") as sidecar, \
             mock.patch.object(catalog, "hash_asset") as download:
            self.assertEqual(
                catalog.resolve_sha256("github", {"assets": []}, selected, "v1", 100),
                SHA_A,
            )
            sidecar.assert_not_called()
            download.assert_not_called()

    def test_sidecar_precedes_download(self):
        selected = asset()
        with mock.patch.object(catalog, "sidecar_sha256", return_value=SHA_B), \
             mock.patch.object(catalog, "hash_asset") as download:
            self.assertEqual(
                catalog.resolve_sha256("github", {"assets": []}, selected, "v1", 100),
                SHA_B,
            )
            download.assert_not_called()

    def test_download_when_nothing_else(self):
        selected = asset()
        with mock.patch.object(catalog, "sidecar_sha256", return_value=None), \
             mock.patch.object(catalog, "hash_asset", return_value=SHA_A) as download:
            self.assertEqual(
                catalog.resolve_sha256("github", {"assets": []}, selected, "v1", 100),
                SHA_A,
            )
            download.assert_called_once()

    def test_reuse_requires_size_and_matching_entry(self):
        selected = asset(size=10)
        previous = catalog_entry(size=10)
        with mock.patch.object(catalog, "sidecar_sha256", return_value=None), \
             mock.patch.object(catalog, "hash_asset", return_value=SHA_B) as download:
            self.assertEqual(
                catalog.resolve_sha256(
                    "github", {"assets": []}, selected, "v1", 100, previous=previous
                ),
                SHA_A,
            )
            download.assert_not_called()

    def test_no_reuse_without_size(self):
        selected = asset(size=None)
        previous = catalog_entry(size=None)
        with mock.patch.object(catalog, "sidecar_sha256", return_value=None), \
             mock.patch.object(catalog, "hash_asset", return_value=SHA_B) as download:
            self.assertEqual(
                catalog.resolve_sha256(
                    "github", {"assets": []}, selected, "v1", 100, previous=previous
                ),
                SHA_B,
            )
            download.assert_called_once()

    def test_rehash_skips_sidecar_and_forces_download(self):
        selected = asset()
        with mock.patch.object(catalog, "sidecar_sha256") as sidecar, \
             mock.patch.object(catalog, "hash_asset", return_value=SHA_B) as download:
            self.assertEqual(
                catalog.resolve_sha256(
                    "github", {"assets": []}, selected, "v1", 100, rehash=True
                ),
                SHA_B,
            )
            sidecar.assert_not_called()
            download.assert_called_once()

    def test_rehash_still_trusts_api_digest(self):
        selected = asset(digest=SHA_A)
        with mock.patch.object(catalog, "hash_asset") as download:
            self.assertEqual(
                catalog.resolve_sha256(
                    "github", {"assets": []}, selected, "v1", 100, rehash=True
                ),
                SHA_A,
            )
            download.assert_not_called()


class ValidationTests(Base):
    def test_changelog_rejected(self):
        with self.assertRaises(catalog.BuildError):
            catalog.validate_package_source(package(changelog="1.0\n- notes"),
                                            Path("packages/foo/manifest.json"))

    def test_library_packages(self):
        path = Path("packages/drako3d/manifest.json")
        lib = package("drako3d", asset="libdrako3d.so.1", target=catalog.LIBRARY_TARGET,
                      provides=["libdrako3d.so.1"])
        catalog.validate_package_source(lib, path)
        for bad in (
            dict(lib, target="sdmc:/switch/drako3d"),       # provides outside the library folder
            dict(lib, provides=[]),
            dict(lib, provides=["drako3d.nro"]),
            dict(lib, provides=["../libx.so.1"]),
            dict(lib, provides=["liba.so.1", "liba.so.1"]),
            dict(lib, provides=["liba.so.1", "LIBA.SO.1"]),
            package("app", target=catalog.LIBRARY_TARGET),  # library folder without provides
        ):
            with self.assertRaises(catalog.BuildError, msg=bad):
                catalog.validate_package_source(bad, path)

    def test_duplicate_provides_rejected_across_packages(self):
        self.write_manifest(
            "kaihen-libs",
            [package("kaihen-libs", url="https://github.com/ouncebrew/kaihen",
                     target=catalog.SYSTEM_TARGET,
                     stripPrefix="sdcard/kaihen/", extractOnly=["lib/", "system.json"],
                     provides=["libounce.so.1"], system=True)],
        )
        self.write_manifest(
            "impostor",
            [package("impostor", asset="libounce.so.1", target=catalog.LIBRARY_TARGET,
                     provides=["libounce.so.1"])],
        )
        errors = catalog.validate_sources()
        self.assertEqual(len(errors), 1)
        self.assertIn("duplicate provided library", errors[0])

    def test_system_package(self):
        path = Path("packages/kaihen-libs/manifest.json")
        system = package("kaihen-libs", url="https://github.com/ouncebrew/kaihen",
                         target=catalog.SYSTEM_TARGET,
                         stripPrefix="sdcard/kaihen/", extractOnly=["lib/", "system.json"],
                         provides=["libounce.so.1", "libstdc++.so.6"], system=True)
        catalog.validate_package_source(system, path)
        for bad in (
            dict(system, target=catalog.LIBRARY_TARGET),
            {k: v for k, v in system.items() if k != "extractOnly"},
            dict(system, extractOnly=["../bin/"]),
            dict(system, system="yes"),
            {k: v for k, v in system.items() if k != "system"},   # sdmc:/kaihen needs system
        ):
            with self.assertRaises(catalog.BuildError, msg=bad):
                catalog.validate_package_source(bad, path)

    def test_kaihen_release_packages(self):
        kaihen = package("kaihen", url="https://github.com/ouncebrew/kaihen",
                         target="sdmc:/",
                         allowUnsafeTarget=True, marker="sdmc:/kaihen/bin/hen/main",
                         stripPrefix="sdcard/", system=True,
                         extractOnly=["kaihen/bin/", "kaihen/lib/", "kaihen/system.json",
                                      "switch/ounceshell/"])
        okaihen = package("okaihen",
                          url="https://github.com/Doofenshmirtz-Homebrew-Incorporated/okaihen",
                          asset="okaihen.zip", target=catalog.SYSTEM_BIN_TARGET, system=True,
                          extractOnly=["ro/main", "hen/main"])
        for good in (kaihen, okaihen):
            catalog.validate_package_source(good, Path("packages/x/manifest.json"))
        for bad in (
            {k: v for k, v in okaihen.items() if k != "system"},       # sdmc:/kaihen/bin needs system
            dict(okaihen, target="sdmc:/switch/okaihen"),
        ):
            with self.assertRaises(catalog.BuildError, msg=bad):
                catalog.validate_package_source(bad, Path("packages/x/manifest.json"))

    def test_resolved_library_asset_must_be_provided(self):
        entry = catalog_entry("drako3d", asset="libdrako3d.so.1", target=catalog.LIBRARY_TARGET,
                              provides=["libdrako3d.so.1"])
        catalog.validate_resolved_package(entry)
        catalog.validate_resolved_package(dict(entry, asset="sdout.zip"))
        with self.assertRaises(catalog.BuildError):
            catalog.validate_resolved_package(dict(entry, asset="libdrako3dd.so.1"))

    def test_schema_file_layout(self):
        layout = [
            {"from": "programs/libinject-manager.nro",
             "to": "sdmc:/switch/libinject-manager/libinject-manager.nro"},
            {"from": "libinject/", "to": "sdmc:/kaihen/libinject/"},
            {"from": "plugins/", "to": "sdmc:/kaihen/plugins/"},
            {"from": "modules/", "to": "sdmc:/kaihen/modules/"},
        ]
        marker = "sdmc:/switch/libinject-manager/libinject-manager.nro"
        appid = "0123456789abcdef"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "schemas").mkdir()
            (root / "appids.json").write_text(json.dumps({"libinject": appid, "other": "fedcba9876543210"}))
            manifest = Path("packages/libinject/manifest.json")

            def source(rules, **extra):
                (root / "schemas" / f"{appid}.json").write_text(json.dumps({"files": rules}))
                value = {"name": "libinject", "url": "https://github.com/a/libinject",
                         "asset": "libinject.zip", "schema": appid, "marker": marker}
                value.update(extra)
                return value

            with mock.patch.object(catalog, "APPIDS", root / "appids.json"), \
                    mock.patch.object(catalog, "SCHEMAS_DIR", root / "schemas"):
                loaded = catalog.validate_package_source(source(layout), manifest)
                self.assertEqual(loaded["files"], layout)
                program = [{"from": "kaihen/contents/0400000000000036/exefs/rtld",
                            "to": "sdmc:/kaihen/contents/0400000000000036/exefs/rtld"},
                           {"from": "x/", "to": "sdmc:/kaihen/contents/0100000000001000/"}]
                self.assertEqual(catalog.validate_package_source(source(layout + program), manifest)["files"],
                                 layout + program)
                self.assertNotIn("target", loaded)
                entry = {k: v for k, v in catalog_entry("libinject", asset="libinject.zip").items()
                         if k != "target"}
                catalog.validate_resolved_package(dict(entry, files=layout, marker=marker, appid=appid))

                for rules, extra in (
                    ([{"from": "bin/", "to": "sdmc:/kaihen/bin/"}] + layout, {}),
                    ([{"from": "x/", "to": "sdmc:/kaihen/other/"}] + layout, {}),
                    ([{"from": "x/", "to": "sdmc:/kaihen/contents/"}] + layout, {}),
                    ([{"from": "rtld", "to": "sdmc:/kaihen/contents/rtld"}] + layout, {}),
                    ([{"from": "rtld", "to": "sdmc:/kaihen/contents/04000000000036/exefs/rtld"}] + layout, {}),
                    ([{"from": "rtld", "to": "sdmc:/kaihen/contents/0400000000000036"}] + layout, {}),
                    ([{"from": "a.json", "to": "sdmc:/kaihen/system.json"}] + layout, {}),
                    ([{"from": "hbmenu.nro", "to": "sdmc:/hbmenu.nro"}] + layout, {}),
                    ([{"from": "a/", "to": "sdmc:/switch/../kaihen/bin/"}] + layout, {}),
                    ([{"from": "a/", "to": "sdmc:/switch/a"}] + layout, {}),
                    ([{"from": "../a", "to": "sdmc:/switch/a"}] + layout, {}),
                    (layout, {"target": "sdmc:/"}),
                    (layout, {"marker": "sdmc:/switch/other.nro"}),
                    (layout, {"extractOnly": ["plugins/"]}),
                    (layout, {"files": layout}),
                    (layout, {"schema": "fedcba9876543210"}),   # another package's APPID
                    (layout, {"name": "unregistered"}),
                ):
                    with self.assertRaises(catalog.BuildError, msg=(rules, extra)):
                        catalog.validate_package_source(source(rules, **extra), manifest)
                with self.assertRaises(catalog.BuildError):
                    catalog.validate_resolved_package(dict(entry, files=layout, marker=marker,
                                                           appid="not-an-appid"))
                self.assertEqual(catalog.validate_appids(), [])
                (root / "schemas" / "stray.json").write_text("{}")
                self.assertEqual(len(catalog.validate_appids()), 1)
        with self.assertRaises(catalog.BuildError):
            catalog.validate_package_source(
                package("libinject", files=layout, marker=marker), Path("m.json"))

    def test_appids_are_assigned_once_and_kept(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("alpha", "beta"):
                (root / "packages" / name).mkdir(parents=True)
                (root / "packages" / name / "manifest.json").write_text(
                    json.dumps({"packages": [package(name)]}))
            with mock.patch.object(catalog, "APPIDS", root / "appids.json"), \
                    mock.patch.object(catalog, "PACKAGES_DIR", root / "packages"):
                self.assertEqual(catalog.assign_appids(), ["alpha", "beta"])
                first = catalog.load_appids()
                self.assertTrue(all(catalog.APPID_RE.fullmatch(v) for v in first.values()))
                self.assertEqual(catalog.assign_appids(), [])
                self.assertEqual(catalog.load_appids(), first)
            catalog.check_appids_kept(first, dict(first, gamma="0000000000000000"))
            for changed in (dict(first, alpha="0000000000000000"),
                            {k: v for k, v in first.items() if k != "beta"}):
                with self.assertRaises(catalog.BuildError):
                    catalog.check_appids_kept(first, changed)
            with self.assertRaises(catalog.BuildError):
                catalog.check_appids({"alpha": "abc"})
            with self.assertRaises(catalog.BuildError):
                catalog.check_appids({"alpha": "0000000000000000", "beta": "0000000000000000"})

    def test_paths(self):
        catalog.validate_sdmc_path("sdmc:/switch/foo", "target")
        for bad in ("sdmc:/switch/../foo", "sdmc:/switch\\foo", "sdmc:/switch/a:b"):
            with self.assertRaises(catalog.BuildError):
                catalog.validate_sdmc_path(bad, "target")
        for bad in ("../foo", "/foo", "a/../b", "a\\b", "a:b"):
            with self.assertRaises(catalog.BuildError):
                catalog.validate_strip_prefix(bad)

    def test_sensitive_targets_and_opt_in(self):
        with self.assertRaises(catalog.BuildError):
            catalog.validate_package_source(package(target="sdmc:/"), Path("m.json"))
        catalog.validate_package_source(
            package(target="sdmc:/", allowUnsafeTarget=True), Path("m.json")
        )
        for target in ("sdmc:/atmosphere", "sdmc:/bootloader", "sdmc:/config/sys-x"):
            with self.assertRaises(catalog.BuildError):
                catalog.validate_package_source(package(target=target), Path("m.json"))
            with self.assertRaises(catalog.BuildError):
                catalog.validate_package_source(
                    package(target=target, allowUnsafeTarget=True), Path("m.json")
                )

    def test_contract_limits(self):
        def base(**extra):
            value = {"name": "foo", "url": "https://github.com/a/b",
                     "target": "sdmc:/switch/foo"}
            value.update(extra)
            return value

        def valid(**extra):
            catalog.validate_package_source(base(**extra), Path("m.json"))

        def invalid(**extra):
            with self.assertRaises(catalog.BuildError):
                catalog.validate_package_source(base(**extra), Path("m.json"))

        valid(name="a" * 63)
        invalid(name="a" * 64)
        for bad in ("foo+bar", "foo@bar"):
            invalid(name=bad)
        valid(title="a" * 95)
        invalid(title="a" * 96)
        valid(author="a" * 63)
        invalid(author="a" * 64)
        valid(description="a" * 511)
        invalid(description="a" * 512)
        valid(icon="https://" + "a" * 503)
        invalid(icon="https://" + "a" * 504)
        invalid(icon="http://example.com/icon.png")
        valid(url="https://" + "a" * 503)
        invalid(url="https://" + "a" * 504)
        invalid(url="http://example.com")
        valid(version="a" * 31)
        invalid(version="a" * 32)
        for cat in ("uti", "app", "game", "sys", "GAME"):
            valid(category=cat)
        for bad_cat in ("emu", "rcmp", "", 123):
            invalid(category=bad_cat)
        valid(release_tag="a" * 63)
        invalid(release_tag="a" * 64)
        valid(asset="a" * 127)
        invalid(asset="a" * 128)
        invalid(asset="a/b")
        valid(target="sdmc:/switch/" + "a" * 242)
        invalid(target="sdmc:/switch/" + "a" * 243)
        valid(marker="sdmc:/" + "a" * 505)
        invalid(marker="sdmc:/" + "a" * 506)
        valid(stripPrefix="a" * 127)
        invalid(stripPrefix="a" * 128)
        valid(published="1" * 24)
        invalid(published="1" * 25)
        valid(size=0)
        invalid(size=-1)

    def test_schema_depends(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schemas = root / "schemas"
            schemas.mkdir()
            appids_file = root / "appids.json"
            appids_file.write_text(json.dumps({
                "app-a": "1111111111111111",
                "lib-b": "2222222222222222",
            }))
            (schemas / "1111111111111111.json").write_text(json.dumps({
                "depends": ["2222222222222222"]
            }))
            with mock.patch.object(catalog, "APPIDS", appids_file), \
                    mock.patch.object(catalog, "SCHEMAS_DIR", schemas):
                validated = catalog.validate_package_source(
                    {"name": "app-a", "url": "https://github.com/a/b",
                     "schema": "1111111111111111"},
                    Path("m.json"),
                )
                self.assertEqual(validated["depends"], ["2222222222222222"])
                # Self-dependency rejected
                (schemas / "1111111111111111.json").write_text(json.dumps({
                    "depends": ["1111111111111111"]
                }))
                with self.assertRaises(catalog.BuildError):
                    catalog.validate_package_source(
                        {"name": "app-a", "url": "https://github.com/a/b",
                         "schema": "1111111111111111"},
                        Path("m.json"),
                    )
                # Unknown APPID rejected
                (schemas / "1111111111111111.json").write_text(json.dumps({
                    "depends": ["9999999999999999"]
                }))
                with self.assertRaises(catalog.BuildError):
                    catalog.validate_package_source(
                        {"name": "app-a", "url": "https://github.com/a/b",
                         "schema": "1111111111111111"},
                        Path("m.json"),
                    )
                # Inline depends without schema rejected
                with self.assertRaises(catalog.BuildError):
                    catalog.validate_package_source(
                        {"name": "app-a", "url": "https://github.com/a/b",
                         "depends": ["2222222222222222"]},
                        Path("m.json"),
                    )

    def test_resolved_contract_limits(self):
        entry = catalog_entry()
        catalog.validate_resolved_package(entry)
        for field, value in (
            ("download_url", "https://" + "a" * 1016),
            ("sha256", "A" * 64),
            ("release_tag", "a" * 64),
        ):
            broken = dict(entry)
            broken[field] = value
            with self.assertRaises(catalog.BuildError):
                catalog.validate_resolved_package(broken)

    def test_duplicate_names_case_insensitive(self):
        self.write_manifest("Foo", [package("Foo")])
        self.write_manifest("foo", [package("foo")])
        errors = catalog.validate_sources()
        self.assertTrue(any("duplicate package name" in error for error in errors))

    def test_folder_name_must_match_package_name(self):
        self.write_manifest("wrong", [package("foo")])
        errors = catalog.validate_sources()
        self.assertTrue(any("does not match package name" in error for error in errors))

    def test_validate_only_does_not_write(self):
        self.write_manifest("foo", [package("foo")])
        errors = catalog.validate_sources()
        self.assertEqual(errors, [])
        self.assertFalse(self.output.exists())


class BuildTests(Base):
    def fake_resolve(self, pkg, max_hash_bytes, previous=None):
        name = pkg["name"]
        return catalog_entry(name=name, target=pkg.get("target", f"sdmc:/switch/{name}")), None

    def test_failure_keeps_previous_and_omits_new(self):
        self.write_manifest("a", [package("a")])
        self.write_manifest("b", [package("b")])
        self.write_previous([catalog_entry("a")])
        calls = []

        def resolve(pkg, max_hash_bytes, previous=None):
            calls.append(pkg["name"])
            if pkg["name"] == "b":
                raise catalog.BuildError("boom")
            return catalog_entry("a"), None

        with mock.patch.object(catalog, "resolve_package", side_effect=resolve):
            result, errors, notes, counts = catalog.build_catalog(
                max_hash_bytes=100, strict=False
            )
        self.assertEqual([entry["name"] for entry in result["packages"]], ["a"])
        self.assertEqual(result["count"], 1)
        self.assertEqual(counts["kept_previous"], 0)
        self.assertTrue(any("boom" in error for error in errors))

    def test_only_keeps_source_packages_and_drops_orphans(self):
        self.write_manifest("a", [package("a")])
        self.write_manifest("b", [package("b")])
        self.write_previous(
            [catalog_entry("a"), catalog_entry("b"), catalog_entry("orphan")]
        )
        with mock.patch.object(catalog, "resolve_package", side_effect=self.fake_resolve):
            result, _, _, _ = catalog.build_catalog(
                max_hash_bytes=100, strict=False, only={"a"}
            )
        names = [entry["name"] for entry in result["packages"]]
        self.assertEqual(names, ["a", "b"])
        self.assertEqual(result["count"], 2)

    def test_failure_keeps_previous_entry(self):
        self.write_manifest("a", [package("a")])
        old = catalog_entry("a", version="old", download_url="https://example.invalid/old.nro")
        self.write_previous([old])
        with mock.patch.object(
            catalog, "resolve_package", side_effect=catalog.BuildError("boom")
        ):
            result, errors, _, counts = catalog.build_catalog(
                max_hash_bytes=100, strict=False
            )
        self.assertEqual(result["packages"], [old])
        self.assertEqual(counts["kept_previous"], 1)
        self.assertTrue(errors)

    def test_strict_fails_on_package_error(self):
        self.write_manifest("a", [package("a")])
        self.write_manifest("b", [package("b")])
        with mock.patch.object(catalog, "resolve_package", side_effect=self.fake_resolve):
            with mock.patch.object(
                catalog, "resolve_package", side_effect=catalog.BuildError("boom")
            ):
                with self.assertRaises(catalog.BuildError):
                    catalog.build_catalog(max_hash_bytes=100, strict=True)

    def test_output_is_stable_and_counted(self):
        self.write_manifest("a", [package("a")])
        self.write_manifest("b", [package("b")])
        with mock.patch.object(catalog, "resolve_package", side_effect=self.fake_resolve):
            first, _, _, _ = catalog.build_catalog(max_hash_bytes=100, strict=False)
            second, _, _, _ = catalog.build_catalog(max_hash_bytes=100, strict=False)
        self.assertEqual(first, second)
        self.assertEqual(first["count"], len(first["packages"]))
        self.assertEqual(
            json.dumps(first, indent=2, ensure_ascii=False),
            json.dumps(second, indent=2, ensure_ascii=False),
        )


if __name__ == "__main__":
    unittest.main()
