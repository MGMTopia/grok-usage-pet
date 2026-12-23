from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BuildConfigTests(unittest.TestCase):
    def test_windows_spec_is_single_resource_source_of_truth(self) -> None:
        spec = (ROOT / "GrokUsagePet.spec").read_text(encoding="utf-8")
        self.assertNotIn("('assets', 'assets')", spec)
        self.assertIn("('skins', 'skins')", spec)
        self.assertIn("'watch_apps'", spec)
        self.assertIn("skins/crt-crab/app.ico", spec)

    def test_pack_script_builds_the_spec_without_duplicate_cli_options(self) -> None:
        script = (ROOT / "pack-windows.ps1").read_text(encoding="utf-8")
        self.assertIn('PyInstaller --noconfirm --clean "GrokUsagePet.spec"', script)
        self.assertNotIn("--add-data", script)
        self.assertNotIn("--hidden-import", script)
        self.assertIn("requirements-build.lock", script)
        self.assertIn("--visual-smoke-test", script)
        self.assertIn("CHANGELOG.md", script)
        self.assertIn("NOTICE.md", script)
        self.assertIn("ASSETS_NOTICE.md", script)
        self.assertIn("THIRD_PARTY_NOTICES.md", script)
        self.assertIn("PILLOW_LICENSE.txt", script)
        self.assertIn("PYTHON_LICENSE.txt", script)
        self.assertIn("LICENSE", script)
        self.assertIn(".sha256", script)
        self.assertIn("secretPatterns", script)
        self.assertIn("build dependency mismatch", script)
        self.assertIn("--require-hashes -r requirements-build.lock", script)
        self.assertIn('$dependencyCheckCode | & $PythonExe -', script)
        self.assertIn('$packageLicenseCode | & $PythonExe -', script)
        self.assertIn('.grok-usage-pet-install', script)
        self.assertIn('grok-usage-pet-portable-v1', script)
        self.assertIn('VERSION must be a numeric semantic version', script)
        self.assertIn('$releaseSkins', script)
        self.assertIn('pack contains extra skins', script)
        self.assertIn('$allowedSkinFiles', script)
        self.assertIn('pack path check failed', script)

    def test_dependency_files_cover_runtime_and_builder(self) -> None:
        runtime = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        build = (ROOT / "requirements-build.txt").read_text(encoding="utf-8")
        lock = (ROOT / "requirements-build.lock").read_text(encoding="utf-8")
        self.assertIn("-r requirements.txt", build)
        self.assertIn("--hash=sha256:", lock)
        pin = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s\\]+)", re.MULTILINE)
        pinned = {name.lower(): version for name, version in pin.findall(runtime + "\n" + build)}
        locked = {name.lower(): version for name, version in pin.findall(lock)}
        for name in ("pillow", "pyinstaller", "pyinstaller-hooks-contrib"):
            self.assertIn(name, pinned)
        # A pin bumped in requirements*.txt without regenerating the hashed
        # lock fails CI's --require-hashes install, so keep them in step.
        for name, version in pinned.items():
            self.assertEqual(locked.get(name), version, f"{name} differs between requirements and lock")
        entries = re.findall(r"^[A-Za-z0-9_.-]+==\S+ \\\n\s+--hash=sha256:[0-9a-f]{64}$", lock, re.MULTILINE)
        self.assertEqual(len(entries), len(locked), "every locked package needs one sha256 hash")

    def test_version_is_documented_consistently(self) -> None:
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        version_module = (ROOT / "app_version.py").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        instructions = (ROOT / "使用说明.txt").read_text(encoding="utf-8")
        usage = (ROOT / "docs" / "USAGE.zh-CN.md").read_text(encoding="utf-8")
        for content in (version_module, readme, changelog, instructions):
            self.assertIn(version, content)
        self.assertIn("0.1.0", changelog)
        self.assertIn(f"## {version}", changelog)
        self.assertIn(f"v{version}", readme)
        self.assertIn(f"GrokUsagePet-v{version}-Windows-x64", readme)
        self.assertIn(f"GrokUsagePet-v{version}-Windows-x64", instructions)
        self.assertIn("启动后检查 GitHub 新版本", instructions)
        self.assertIn("启动后检查 GitHub 新版本", usage)
        self.assertNotIn("没有遥测、广告或自动更新", usage)
        spec = (ROOT / "GrokUsagePet.spec").read_text(encoding="utf-8")
        self.assertIn("app_update", spec)
        self.assertIn("pet_settings", spec)
        self.assertIn("info_modules", spec)
        self.assertIn("quota_module", spec)
        self.assertIn("clock_module", spec)
        self.assertIn("localization", spec)
        workflow_test = (ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
        # Compile every module, so new files are never left out of CI.
        self.assertIn("python -m compileall -q -l . tests", workflow_test)

    def test_skins_dir_only_contains_release_themes(self) -> None:
        import skin_catalog

        ids = {
            path.parent.name
            for path in (ROOT / "skins").glob("*/pet.json")
        }
        self.assertEqual(ids, set(skin_catalog.RELEASE_SKIN_IDS))
        script = (ROOT / "pack-windows.ps1").read_text(encoding="utf-8")
        for skin_id in skin_catalog.RELEASE_SKIN_IDS:
            self.assertIn(skin_id, script)

    def test_code_and_asset_licenses_are_separate(self) -> None:
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        assets = (ROOT / "ASSETS_NOTICE.md").read_text(encoding="utf-8")
        self.assertIn("MIT License", license_text)
        self.assertIn("megumi-kato", assets)
        self.assertIn("skins/chujiu/", assets)

    def test_release_workflow_binds_tag_version_and_changelog(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn('if ($env:GITHUB_REF_NAME -ne $expected)', workflow)
        self.assertIn("CHANGELOG section for $version not found", workflow)
        self.assertIn("--notes-file release-notes.md", workflow)
        self.assertIn("--require-hashes -r requirements-build.lock", workflow)
        self.assertIn("persist-credentials: false", workflow)
        self.assertIn("actions/attest@1e69f48acb82d1966a394da916b4c1698aa569d6", workflow)
        self.assertIn("--draft", workflow)
        self.assertIn("--draft=false", workflow)

    def test_workflows_pin_actions_to_commit_shas(self) -> None:
        for name in ("test.yml", "release.yml", "mac-check.yml"):
            workflow = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
            uses = re.findall(r"^\s*-?\s*uses:\s*([^\s#]+)", workflow, flags=re.MULTILINE)
            self.assertTrue(uses, name)
            for action in uses:
                revision = action.rsplit("@", 1)[-1]
                self.assertRegex(revision, r"^[0-9a-f]{40}$", f"{name}: {action}")

    def test_mac_pack_script_bundles_every_spec_module(self) -> None:
        spec = (ROOT / "GrokUsagePet.spec").read_text(encoding="utf-8")
        block = spec.split("hiddenimports=[", 1)[1].split("]", 1)[0]
        spec_modules = set(re.findall(r"'([\w.]+)'", block))
        script = (ROOT / "pack-mac.sh").read_text(encoding="utf-8")
        listed = script.split("for module in", 1)[1].split("; do", 1)[0]
        mac_modules = set(listed.replace("\\", " ").split())
        self.assertTrue(spec_modules)
        self.assertEqual(spec_modules - mac_modules, set())


if __name__ == "__main__":
    unittest.main()
