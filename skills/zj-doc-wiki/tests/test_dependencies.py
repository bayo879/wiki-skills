"""Automatic parser discovery, isolated installation and bounded retries."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import cli
import dependencies
import ingest
import parser_worker
from dependencies import ParserDependencies
from errors import WikiError


class DependencyTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.parsers = ParserDependencies(self.root)

    def test_existing_python_backend_is_reused_without_installation(self):
        with mock.patch.object(dependencies.importlib.util, "find_spec", return_value=object()), \
             mock.patch.object(self.parsers, "_installed", return_value=True), \
             mock.patch.object(self.parsers, "_run") as run:
            python = self.parsers.ensure_python("pymupdf")
        self.assertEqual(python, Path(sys.executable))
        self.assertEqual(self.parsers.events, [])
        run.assert_not_called()
        self.assertFalse((self.root / ".wiki").exists())

    def test_missing_backend_installs_only_in_workspace_and_is_cached(self):
        commands = []

        def run(command, **kwargs):
            commands.append(command)
            return b""

        with mock.patch.object(dependencies.importlib.util, "find_spec", return_value=None), \
             mock.patch.object(self.parsers, "_installed", return_value=True), \
             mock.patch.object(self.parsers, "_run", side_effect=run):
            python = self.parsers.ensure_python("pymupdf")
            self.assertEqual(self.parsers.ensure_python("pymupdf"), python)
        self.assertEqual(python, self.parsers.python)
        self.assertEqual(commands[0][:3], [sys.executable, "-m", "venv"])
        self.assertEqual(commands[1], [str(python), "-m", "pip", "--version"])
        self.assertEqual(commands[2][:4], [str(python), "-m", "pip", "install"])
        self.assertIn("--only-binary=:all:", commands[2])
        self.assertEqual(commands[2][-1], dependencies.PACKAGES["pymupdf"])
        self.assertEqual(len(commands), 3)
        self.assertEqual(self.parsers.events[0]["status"], "installed")

    def test_workspace_backend_is_reused_by_a_later_ingest(self):
        self.parsers.python.parent.mkdir(parents=True)
        self.parsers.python.touch()
        with mock.patch.object(dependencies.importlib.util, "find_spec", return_value=None), \
             mock.patch.object(self.parsers, "_installed", return_value=True), \
             mock.patch.object(self.parsers, "_run") as run:
            self.assertEqual(self.parsers.ensure_python("pymupdf"), self.parsers.python)
        run.assert_not_called()
        self.assertEqual(self.parsers.events[0]["status"], "reused")

    def test_failed_install_is_not_retried_for_each_document(self):
        with mock.patch.object(dependencies.importlib.util, "find_spec", return_value=None), \
             mock.patch.object(self.parsers, "_prepare_environment"), \
             mock.patch.object(self.parsers, "_run", side_effect=RuntimeError("Network unavailable")) as run:
            for _ in range(3):
                with self.assertRaises(WikiError) as error:
                    self.parsers.ensure_python("pymupdf")
                self.assertEqual(error.exception.code, "E_DEPENDENCY")
        self.assertEqual(run.call_count, 1)
        self.assertEqual(len(self.parsers.events), 1)

    def test_disabled_installation_never_creates_an_environment(self):
        parsers = ParserDependencies(self.root, auto_install=False)
        with mock.patch.object(dependencies.importlib.util, "find_spec", return_value=None), \
             mock.patch.object(parsers, "_run") as run:
            with self.assertRaises(WikiError) as error:
                parsers.ensure_python("xlrd")
        self.assertEqual(error.exception.code, "E_DEPENDENCY")
        run.assert_not_called()
        self.assertFalse((self.root / ".wiki").exists())

    def test_pdf_uses_pure_python_fallback_when_native_install_is_unavailable(self):
        error = WikiError("E_DEPENDENCY", "No native wheel", "", 1)
        with mock.patch.object(self.parsers, "parse", side_effect=[error, "PDF body"]) as parse:
            self.assertEqual(self.parsers.parse_pdf(b"PDF"), ("PDF body", "pypdf"))
        self.assertEqual([call.args[0] for call in parse.call_args_list], ["pymupdf", "pypdf"])

    def test_existing_workspace_pypdf_is_used_without_trying_to_install_native_parser(self):
        with mock.patch.object(self.parsers, "_find_python", side_effect=[None, self.parsers.python]) as find, \
             mock.patch.object(self.parsers, "parse", return_value="PDF text") as parse:
            self.assertEqual(self.parsers.parse_pdf(b"PDF"), ("PDF text", "pypdf"))
            self.assertEqual(self.parsers.parse_pdf(b"PDF2"), ("PDF text", "pypdf"))
        self.assertEqual(find.call_count, 2)
        self.assertEqual([call.args[0] for call in parse.call_args_list], ["pypdf", "pypdf"])

    def test_parse_error_does_not_trigger_another_installation(self):
        error = WikiError("E_PARSE", "Encrypted PDF", "", 1)
        with mock.patch.object(self.parsers, "parse", side_effect=error) as parse:
            with self.assertRaises(WikiError):
                self.parsers.parse_pdf(b"PDF")
        self.assertEqual(parse.call_count, 1)

    def test_worker_receives_bytes_and_runs_with_timeout(self):
        with mock.patch.object(self.parsers, "ensure_python", return_value=self.parsers.python), \
             mock.patch.object(self.parsers, "_run", return_value=b"Parsed body") as run:
            self.assertEqual(self.parsers.parse("striprtf", b"RTF"), "Parsed body")
        command = run.call_args.args[0]
        self.assertEqual(command, [str(self.parsers.python), str(dependencies.WORKER), "striprtf"])
        self.assertEqual(run.call_args.kwargs, {"timeout": 45, "data": b"RTF"})

    def test_external_environment_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as outside:
            (self.root / ".wiki").mkdir()
            (self.root / ".wiki/deps").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(WikiError) as error:
                ParserDependencies(self.root)
        self.assertEqual(error.exception.code, "E_PATH")

    def test_subprocess_has_no_interactive_stdin_and_handles_timeout(self):
        with mock.patch.dict(os.environ, {"PIP_TARGET": "/outside-workspace"}), \
             mock.patch.object(dependencies.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"ok", b"")) as run:
            self.assertEqual(self.parsers._run(["tool"], timeout=2), b"ok")
        self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(run.call_args.kwargs["env"]["PIP_NO_INPUT"], "1")
        self.assertNotIn("PIP_TARGET", run.call_args.kwargs["env"])
        with mock.patch.object(dependencies.subprocess, "run", side_effect=subprocess.TimeoutExpired("tool", 2)):
            with self.assertRaises(RuntimeError):
                self.parsers._run(["tool"], timeout=2)

    def test_existing_office_is_used_without_package_manager(self):
        with mock.patch.object(self.parsers, "office_tool", return_value="/usr/bin/soffice"), \
             mock.patch.object(self.parsers, "_run") as run:
            self.assertEqual(self.parsers.ensure_office(), "/usr/bin/soffice")
        run.assert_not_called()

    def test_macos_missing_office_uses_existing_homebrew_then_verifies(self):
        with mock.patch.object(dependencies.sys, "platform", "darwin"), \
             mock.patch.object(dependencies.shutil, "which", side_effect=lambda name: "/opt/homebrew/bin/brew" if name == "brew" else None), \
             mock.patch.object(self.parsers, "office_tool", side_effect=[None, "/Applications/LibreOffice.app/Contents/MacOS/soffice"]), \
             mock.patch.object(self.parsers, "_run", return_value=b"") as run:
            self.parsers.ensure_office()
        self.assertEqual(run.call_args_list[0].args[0], ["/opt/homebrew/bin/brew", "install", "--cask", "libreoffice"])
        self.assertEqual(run.call_args_list[1].args[0][-1], "--version")
        self.assertEqual(self.parsers.events[0]["backend"], "libreoffice")

    def test_missing_office_manager_fails_once_without_privilege_escalation(self):
        with mock.patch.object(self.parsers, "office_tool", return_value=None), \
             mock.patch.object(dependencies.shutil, "which", return_value=None), \
             mock.patch.object(self.parsers, "_run") as run:
            for _ in range(2):
                with self.assertRaises(WikiError):
                    self.parsers.ensure_office()
        run.assert_not_called()
        self.assertEqual(len(self.parsers.events), 1)

    def test_windows_office_install_is_noninteractive(self):
        with mock.patch.object(dependencies.os, "name", "nt"), \
             mock.patch.object(dependencies.sys, "platform", "win32"), \
             mock.patch.object(dependencies.shutil, "which", side_effect=lambda name: "winget.exe" if name == "winget" else None), \
             mock.patch.object(self.parsers, "office_tool", side_effect=[None, "soffice.exe"]), \
             mock.patch.object(self.parsers, "_run", return_value=b"") as run:
            self.parsers.ensure_office()
        command = run.call_args_list[0].args[0]
        self.assertEqual(command[:3], ["winget.exe", "install", "--id"])
        self.assertIn("--disable-interactivity", command)

    def test_linux_install_requires_existing_root_privileges(self):
        with mock.patch.object(dependencies.sys, "platform", "linux"), \
             mock.patch.object(dependencies.os, "geteuid", return_value=0), \
             mock.patch.object(dependencies.shutil, "which", side_effect=lambda name: "/usr/bin/apt-get" if name == "apt-get" else None), \
             mock.patch.object(self.parsers, "office_tool", side_effect=[None, "/usr/bin/soffice"]), \
             mock.patch.object(self.parsers, "_run", return_value=b"") as run:
            self.parsers.ensure_office()
        self.assertEqual(run.call_args_list[0].args[0], ["/usr/bin/apt-get", "install", "-y", "libreoffice"])

    def test_failed_environment_creation_is_not_repeated_for_pdf_fallback(self):
        with mock.patch.object(dependencies.importlib.util, "find_spec", return_value=None), \
             mock.patch.object(self.parsers, "_run", side_effect=RuntimeError("ensurepip missing")) as run:
            with self.assertRaises(WikiError):
                self.parsers.parse_pdf(b"PDF")
        self.assertEqual(run.call_count, 1)

    def test_offline_wheel_installs_executes_worker_and_is_reused(self):
        wheelhouse = self.root / "wheelhouse"
        wheelhouse.mkdir()
        wheel = wheelhouse / "striprtf-0.0.99-py3-none-any.whl"
        files = {
            "striprtf/__init__.py": "",
            "striprtf/striprtf.py": "def rtf_to_text(text, errors='strict'):\n    return 'Offline parser fixture'\n",
            "striprtf-0.0.99.dist-info/METADATA": "Metadata-Version: 2.1\nName: striprtf\nVersion: 0.0.99\n",
            "striprtf-0.0.99.dist-info/WHEEL": "Wheel-Version: 1.0\nGenerator: wiki-test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        }
        files["striprtf-0.0.99.dist-info/RECORD"] = "".join(f"{name},,\n" for name in files) + "striprtf-0.0.99.dist-info/RECORD,,\n"
        with zipfile.ZipFile(wheel, "w") as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        with mock.patch.dict(os.environ, {"PIP_NO_INDEX": "1", "PIP_FIND_LINKS": str(wheelhouse)}), \
             mock.patch.object(dependencies.importlib.util, "find_spec", return_value=None):
            self.assertEqual(self.parsers.parse("striprtf", b"{\\rtf1 Fixture}"), "Offline parser fixture")
            reused = ParserDependencies(self.root)
            self.assertEqual(reused.parse("striprtf", b"{\\rtf1 Fixture}"), "Offline parser fixture")
        self.assertEqual(self.parsers.events[0]["status"], "installed")
        self.assertEqual(reused.events[0]["status"], "reused")


class ExtractionIntegrationTests(unittest.TestCase):
    def test_missing_pdf_backend_is_installed_and_used(self):
        parsers = mock.Mock()
        parsers.parse_pdf.return_value = ("PDF text", "pymupdf")
        with mock.patch.object(ingest, "pdf_to_text", return_value=("", "")):
            self.assertEqual(ingest.extract_text(Path("a.pdf"), b"PDF", dependencies=parsers),
                             ("PDF text", "pymupdf"))
        parsers.parse_pdf.assert_called_once_with(b"PDF")

    def test_scan_does_not_install_a_different_backend(self):
        parsers = mock.Mock()
        with mock.patch.object(ingest, "pdf_to_text", return_value=("", "pymupdf")):
            self.assertEqual(ingest.extract_text(Path("a.pdf"), b"PDF", dependencies=parsers), ("", "pymupdf"))
        parsers.parse_pdf.assert_not_called()

    def test_old_excel_and_rtf_use_lightweight_packages_when_office_is_missing(self):
        parsers = mock.Mock()
        parsers.office_tool.return_value = None
        parsers.parse.return_value = "Text"
        with mock.patch.object(ingest, "legacy_to_text", return_value=("", "")):
            for suffix, backend in ((".xls", "xlrd"), (".rtf", "striprtf")):
                self.assertEqual(ingest.extract_text(Path("old" + suffix), b"old", temp_dir=Path("tmp"), dependencies=parsers),
                                 ("Text", backend))
                parsers.parse.assert_called_with(backend, b"old")
        parsers.ensure_office.assert_not_called()

    def test_old_powerpoint_installs_office_and_retries_conversion(self):
        parsers = mock.Mock()
        parsers.office_tool.return_value = None
        parsers.ensure_office.return_value = "/soffice"
        with mock.patch.object(ingest, "legacy_to_text", side_effect=[("", ""), ("Slides", "libreoffice.pptx")]) as convert:
            self.assertEqual(ingest.extract_text(Path("old.ppt"), b"old", temp_dir=Path("tmp"), dependencies=parsers),
                             ("Slides", "libreoffice.pptx"))
        self.assertEqual(convert.call_args.kwargs["office_tool"], "/soffice")

    def test_ingest_reports_dependency_installations_and_keeps_json_valid(self):
        previous = Path.cwd()
        with tempfile.TemporaryDirectory() as directory:
            os.chdir(directory)
            try:
                Path("source.pdf").write_bytes(b"PDF")
                output = io.StringIO()
                parsers = mock.Mock()
                parsers.events = [{"backend": "pymupdf", "status": "installed"}]
                parsers.parse_pdf.return_value = ("Extracted PDF", "pymupdf")
                with mock.patch("catalog.ParserDependencies", return_value=parsers), \
                     mock.patch.object(ingest, "pdf_to_text", return_value=("", "")), \
                     contextlib.redirect_stdout(output):
                    code = cli.main(["ingest", "--json"])
                self.assertEqual(code, 0)
                report = json.loads(output.getvalue())["data"]
                self.assertEqual(report["dependencies"], parsers.events)
                self.assertEqual(report["ingested"], ["source.pdf"])
                from manifest import load_manifest
                self.assertEqual(load_manifest(Path.cwd())["sources"]["source.pdf"]["parser"], "pymupdf")
            finally:
                os.chdir(previous)

    def test_rtf_worker_delegates_encoding_to_parser(self):
        convert = mock.Mock(return_value="Chinese text")
        module = types.ModuleType("striprtf.striprtf")
        module.rtf_to_text = convert
        with mock.patch.dict(sys.modules, {"striprtf": types.ModuleType("striprtf"), "striprtf.striprtf": module}):
            self.assertEqual(parser_worker.extract("striprtf", b"{\\rtf1 Text}"), "Chinese text")
        convert.assert_called_once_with("{\\rtf1 Text}", errors="replace")


if __name__ == "__main__":
    unittest.main()
