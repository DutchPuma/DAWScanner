import io
import os
import re
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

import mkbundle


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src = self.root / "My App"
        (self.src / "data").mkdir(parents=True)
        (self.src / "leeg").mkdir()
        (self.src / "data" / "a.txt").write_text("wat data\n")
        (self.src / ".DS_Store").write_text("junk")
        (self.src / "__pycache__").mkdir()
        (self.src / "__pycache__" / "x.pyc").write_text("junk")
        (self.src / "index.db").write_text("mijn projectmappen")
        (self.src / "index.db-wal").write_text("lokaal")
        (self.src / "index.db.scan.json").write_text('{"phase": "done"}')
        (self.src / "index.db.scan.log").write_text("persoonlijk pad")
        (self.src / ".env").write_text("SECRET=persoonlijk")
        (self.src / ".env.example").write_text("SECRET=\n")
        (self.src / "dist").mkdir()
        (self.src / "dist" / "oude-versie.run").write_text("oud")
        (self.src / "dist" / "index.db").write_text("ook persoonlijk")
        self.script = self.src / "run.sh"
        self.script.write_text('#!/usr/bin/env bash\necho "app: $*"\necho "hier: $(dirname "$0")"\n')
        self.script.chmod(0o755)

        self.out = self.root / "out"
        self.out.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        self.prefix = self.root / "prefix"
        self.data_home = self.home / ".local" / "share"

    # helpers -------------------------------------------------------------

    def build(self, **kwargs):
        params = {
            "name": "My App",
            "version": "1.2.3",
            "out": self.out,
        }
        params.update(kwargs)
        return mkbundle.build(self.src, **params)

    def bundle(self):
        return next(self.out.glob("*.run"))

    def run_bundle(self, *args):
        env = {
            "HOME": str(self.home),
            "XDG_DATA_HOME": str(self.data_home),
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "TMPDIR": str(self.root / "tmp"),
        }
        (self.root / "tmp").mkdir(exist_ok=True)
        return subprocess.run(
            [str(self.bundle()), *args],
            text=True,
            capture_output=True,
            env=env,
        )

    def install(self, *extra):
        result = self.run_bundle("--prefix", str(self.prefix), *extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    # tests ---------------------------------------------------------------

    def test_bundle_is_single_executable_file(self):
        bundle = self.build()
        self.assertTrue(bundle.is_file())
        self.assertEqual(bundle.name, "my-app-1.2.3.run")
        self.assertTrue(os.access(bundle, os.X_OK))
        self.assertTrue(bundle.read_bytes().startswith(b"#!/usr/bin/env bash\n"))
        self.assertIn(b"PAYLOAD_SHA256=", bundle.read_bytes()[:4096])

        # De bash-header moet syntactisch kloppen (payload niet meelezen).
        data = bundle.read_bytes()
        offset = int(re.search(rb"PAYLOAD_OFFSET=(\d{20})", data).group(1))
        header = self.root / "header.sh"
        header.write_bytes(data[:offset])
        check = subprocess.run(["bash", "-n", str(header)], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr)

    def test_info_works_without_installing(self):
        self.build()
        result = self.run_bundle("--info")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("My App 1.2.3", result.stdout)
        self.assertIn("installed:     no", result.stdout)
        self.assertFalse(self.prefix.exists())

    def test_install_launcher_desktop_and_uninstall(self):
        self.build()
        self.install()

        app_dir = self.prefix / "share" / "my-app"
        self.assertEqual((app_dir / "data" / "a.txt").read_text(), "wat data\n")
        self.assertTrue((app_dir / "leeg").is_dir())
        self.assertFalse((app_dir / ".DS_Store").exists())
        self.assertFalse((app_dir / "__pycache__").exists())
        self.assertFalse((app_dir / "index.db").exists())
        self.assertFalse((app_dir / "index.db-wal").exists())
        self.assertFalse((app_dir / "index.db.scan.json").exists())
        self.assertFalse((app_dir / "index.db.scan.log").exists())
        self.assertFalse((app_dir / ".env").exists())
        self.assertTrue((app_dir / ".env.example").exists())
        self.assertFalse((app_dir / "dist").exists())

        launcher = self.prefix / "bin" / "my-app"
        self.assertTrue(os.access(launcher, os.X_OK))
        run = subprocess.run([str(launcher), "een", "twee"], text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("app: een twee", run.stdout)
        self.assertIn(str(app_dir), run.stdout)

        desktop = self.data_home / "applications" / "my-app.desktop"
        text = desktop.read_text()
        self.assertIn("Name=My App", text)
        self.assertIn(f'Exec="{launcher}"', text)
        self.assertIn("Terminal=true", text)

        again = self.run_bundle("--prefix", str(self.prefix))
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("already exists", again.stderr)

        self.install("--force")
        removed = self.run_bundle("--uninstall", "--prefix", str(self.prefix))
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertFalse(app_dir.exists())
        self.assertFalse(launcher.exists())
        self.assertFalse(desktop.exists())

    def test_update_and_uninstall_keep_app_data(self):
        self.build(slug="flp-scanner-app")
        index = self.data_home / "flp-scanner" / "index.db"
        index.parent.mkdir(parents=True)
        index.write_text("gescande projecten")

        self.install()
        self.install("--force")
        self.assertEqual(index.read_text(), "gescande projecten")

        removed = self.run_bundle("--uninstall", "--prefix", str(self.prefix))
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertFalse((self.prefix / "share" / "flp-scanner-app").exists())
        self.assertEqual(index.read_text(), "gescande projecten")

    def test_data_only_bundle_installs_without_launcher(self):
        (self.src / "run.sh").unlink()
        self.build(entry="none")
        self.install()
        app_dir = self.prefix / "share" / "my-app"
        self.assertTrue((app_dir / "data" / "a.txt").is_file())
        self.assertFalse((self.prefix / "bin" / "my-app").exists())
        self.assertFalse((self.data_home / "applications" / "my-app.desktop").exists())

    def test_icon_and_gui_mode_in_desktop_entry(self):
        icon = self.root / "logo.png"
        icon.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        self.build(icon=str(icon), gui_app=True)
        self.install()
        desktop = (self.data_home / "applications" / "my-app.desktop").read_text()
        self.assertIn("Terminal=false", desktop)
        self.assertIn(f"Icon={self.prefix / 'share' / 'my-app' / '.mkbundle' / 'icon.png'}", desktop)
        self.assertTrue((self.prefix / "share" / "my-app" / ".mkbundle" / "icon.png").is_file())

    def test_corrupted_payload_is_refused(self):
        bundle = self.build()
        data = bytearray(bundle.read_bytes())
        offset = int(re.search(rb"PAYLOAD_OFFSET=(\d{20})", bytes(data)).group(1))
        data[offset + 40] ^= 0xFF
        broken = self.root / "broken.run"
        broken.write_bytes(bytes(data))
        broken.chmod(0o755)
        # run_bundle gebruikt het originele bestand; test het kapotte apart.
        broken_result = subprocess.run(
            [str(broken), "--prefix", str(self.prefix)],
            text=True,
            capture_output=True,
            env={
                "HOME": str(self.home),
                "XDG_DATA_HOME": str(self.data_home),
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            },
        )
        self.assertNotEqual(broken_result.returncode, 0)
        self.assertIn("damaged", broken_result.stderr)
        self.assertFalse((self.prefix / "share" / "my-app").exists())

    def test_installer_survives_a_realpath_without_dash_m(self):
        """BSD/macOS-realpath kent -m niet; daar mag het script niet op stuklopen."""
        self.build()
        shim = self.root / "shim"
        shim.mkdir()
        fake = shim / "realpath"
        fake.write_text("#!/bin/sh\necho 'realpath: illegal option -- m' >&2\nexit 1\n")
        fake.chmod(0o755)
        (self.root / "tmp").mkdir(exist_ok=True)
        result = subprocess.run(
            [str(self.bundle()), "--prefix", str(self.prefix / "diep" / "..") + "/"],
            text=True,
            capture_output=True,
            env={
                "HOME": str(self.home),
                "XDG_DATA_HOME": str(self.data_home),
                "PATH": f"{shim}:{os.environ.get('PATH', '/usr/bin:/bin')}",
                "TMPDIR": str(self.root / "tmp"),
            },
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("illegal option", result.stderr)
        self.assertTrue((self.prefix / "share" / "my-app" / "data" / "a.txt").is_file(),
                        list(self.root.rglob("a.txt")))

    def test_build_rejects_bad_entry_and_existing_output(self):
        with self.assertRaises(mkbundle.BuildError):
            self.build(entry="bestaat-niet.sh")
        bundle = self.build()
        with self.assertRaises(mkbundle.BuildError):
            self.build()
        self.assertTrue(bundle.exists())
        self.build(force=True)

    def test_entry_outside_folder_is_rejected(self):
        outside = self.root / "buiten.sh"
        outside.write_text("#!/bin/sh\necho nee\n")
        outside.chmod(0o755)
        with self.assertRaises(mkbundle.BuildError):
            self.build(entry="../buiten.sh")

    def test_build_into_source_folder_does_not_include_itself(self):
        target = self.src / "pakket.run"
        mkbundle.build(self.src, out=target, name="My App", version="1.0")
        mkbundle.build(self.src, out=target, name="My App", version="1.0", force=True)
        data = target.read_bytes()
        offset = int(re.search(rb"PAYLOAD_OFFSET=(\d{20})", data).group(1))
        with tarfile.open(fileobj=io.BytesIO(data[offset:]), mode="r:gz") as tar:
            names = tar.getnames()
        self.assertNotIn("pakket.run", names)
        self.assertFalse(any(n.endswith(".partial") for n in names))
        self.assertIn("data/a.txt", names)

        # Bouwen in een submap van de bron: die submap hoort niet in de bundel.
        in_subdir = mkbundle.build(self.src, out=self.src / "dist" / "pakket.run", name="My App", version="1.0")
        data = in_subdir.read_bytes()
        offset = int(re.search(rb"PAYLOAD_OFFSET=(\d{20})", data).group(1))
        with tarfile.open(fileobj=io.BytesIO(data[offset:]), mode="r:gz") as tar:
            sub_names = tar.getnames()
        self.assertFalse(any(n == "dist" or n.startswith("dist/") for n in sub_names))
        self.assertIn("data/a.txt", sub_names)

    def test_slug_and_version_shape_the_output_name(self):
        bundle = self.build(name="Mijn Muziek Pakket", version="2.0", slug="muziek")
        self.assertEqual(bundle.name, "muziek-2.0.run")


if __name__ == "__main__":
    unittest.main()
