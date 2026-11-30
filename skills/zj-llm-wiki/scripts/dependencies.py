"""Discover parsers and install missing dependencies without changing global Python."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

from errors import WikiError
from workspace import inside_root


PACKAGES = {
    "pymupdf": "pymupdf>=1.24,<2",
    "pypdf": "pypdf>=5,<7",
    "xlrd": "xlrd>=2,<3",
    "striprtf": "striprtf>=0.0.26,<1",
}
INSTALL_TIMEOUT = 180
OFFICE_INSTALL_TIMEOUT = 600
PARSE_TIMEOUT = 45
WORKER = Path(__file__).with_name("parser_worker.py")


class ParserDependencies:
    """One ingest's discovery results and bounded installation attempts."""

    def __init__(self, root, *, auto_install=True):
        self.root = Path(root).resolve()
        self.environment = inside_root(
            self.root, ".wiki/deps/python", "parser environment",
            "keep .wiki/deps inside the workspace, not an external symlink",
        )
        self.python = self.environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        self.auto_install = auto_install
        self.events = []
        self._backends = {}
        self._discovered = {}
        self._failures = {}
        self._environment_ready = False
        self._environment_error = ""
        self._pdf_backend = None

    def _run(self, command, *, timeout, data=None):
        env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
                   PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1",
                   HOMEBREW_NO_AUTO_UPDATE="1", NONINTERACTIVE="1")
        for name in ("PIP_TARGET", "PIP_PREFIX", "PIP_ROOT", "PIP_USER"):
            env.pop(name, None)
        temporary = self.root / ".wiki/tmp/dependencies"
        if temporary.is_dir():
            env.update(TMPDIR=str(temporary), TMP=str(temporary), TEMP=str(temporary))
        options = {"input": data} if data is not None else {"stdin": subprocess.DEVNULL}
        try:
            result = subprocess.run(command, capture_output=True, timeout=timeout,
                                    env=env, check=False, **options)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeError(str(error)) from error
        if result.returncode:
            detail = (result.stderr or result.stdout).decode("utf-8", "replace").strip()
            raise RuntimeError(detail[-1200:] or f"command exited with {result.returncode}")
        return result.stdout

    def _installed(self, module, python):
        try:
            self._run([str(python), "-c", f"import {module}"], timeout=15)
            return True
        except RuntimeError:
            return False

    def _failure(self, backend, detail):
        error = WikiError(
            "E_DEPENDENCY", f"parser dependency {backend} is unavailable: {detail}",
            "check the network, package index or installation permissions, then re-run ingest; "
            "alternatively export to PPTX/DOCX/XLSX or searchable PDF; "
            "set ingest.auto_install_dependencies=false to disable automatic installation", 1,
        )
        self._failures[backend] = error
        self.events.append({"backend": backend, "status": "failed", "message": error.message,
                            "hint": error.next_step})
        return error

    def _prepare_environment(self):
        if self._environment_ready:
            return
        if self._environment_error:
            raise RuntimeError(self._environment_error)
        try:
            temporary = inside_root(self.root, ".wiki/tmp/dependencies", "parser temporary directory",
                                    "keep temporary parser files inside the workspace")
            temporary.mkdir(parents=True, exist_ok=True)
            if not self.python.is_file():
                self.environment.parent.mkdir(parents=True, exist_ok=True)
                self._run([sys.executable, "-m", "venv", str(self.environment)], timeout=45)
            self._run([str(self.python), "-m", "pip", "--version"], timeout=15)
        except (RuntimeError, OSError) as error:
            self._environment_error = str(error)
            raise RuntimeError(self._environment_error) from error
        self._environment_ready = True

    def _find_python(self, backend):
        if backend in self._backends:
            return self._backends[backend]
        if backend in self._discovered:
            return self._discovered[backend]
        try:
            available = importlib.util.find_spec(backend) is not None
        except (ImportError, ValueError):
            available = False
        if available and self._installed(backend, sys.executable):
            self._backends[backend] = Path(sys.executable)
            return self._backends[backend]
        if self.python.is_file() and self._installed(backend, self.python):
            self._backends[backend] = self.python
            self.events.append({"backend": backend, "status": "reused", "python": str(self.python)})
            return self.python
        self._discovered[backend] = None
        return None

    def ensure_python(self, backend):
        existing = self._find_python(backend)
        if existing:
            return existing
        if backend in self._failures:
            raise self._failures[backend]
        if not self.auto_install:
            raise self._failure(backend, "automatic installation is disabled (or this is a dry run)")
        sys.stderr.write(f"parser: installing {backend} in {self.environment}\n")
        try:
            self._prepare_environment()
            cache = inside_root(self.root, ".wiki/tmp/pip-cache", "pip cache",
                                "keep temporary parser files inside the workspace")
            self._run([
                str(self.python), "-m", "pip", "install", "--no-input",
                "--disable-pip-version-check", "--only-binary=:all:",
                "--prefix", str(self.environment), "--no-user",
                "--retries", "1", "--timeout", "15", "--cache-dir", str(cache), PACKAGES[backend],
            ], timeout=INSTALL_TIMEOUT)
            if not self._installed(backend, self.python):
                raise RuntimeError("installation finished but the parser cannot be imported")
        except (RuntimeError, OSError) as error:
            raise self._failure(backend, str(error)) from error
        self._backends[backend] = self.python
        self.events.append({"backend": backend, "status": "installed", "python": str(self.python)})
        sys.stderr.write(f"parser: {backend} ready\n")
        return self.python

    def parse(self, backend, data):
        python = self.ensure_python(backend)
        try:
            return self._run([str(python), str(WORKER), backend],
                             timeout=PARSE_TIMEOUT, data=data).decode("utf-8").strip()
        except (RuntimeError, UnicodeDecodeError) as error:
            raise WikiError("E_PARSE", f"{backend} could not parse the file: {error}",
                            "check that the file opens normally and is not encrypted; "
                            "image-only files need OCR, not another parser installation", 1) from error

    def parse_pdf(self, data):
        if self._pdf_backend:
            return self.parse(self._pdf_backend, data), self._pdf_backend
        for backend in ("pymupdf", "pypdf"):
            if self._find_python(backend):
                self._pdf_backend = backend
                return self.parse(backend, data), backend
        for backend in ("pymupdf", "pypdf"):
            try:
                text = self.parse(backend, data)
                self._pdf_backend = backend
                return text, backend
            except WikiError as error:
                if error.code != "E_DEPENDENCY" or backend == "pypdf":
                    raise

    def office_tool(self):
        tool = shutil.which("soffice") or shutil.which("libreoffice")
        if tool:
            return tool
        candidates = [Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"),
                      Path.home() / "Applications/LibreOffice.app/Contents/MacOS/soffice"]
        if os.name == "nt":
            candidates = [Path(os.environ.get(name, "C:/Program Files")) /
                          "LibreOffice/program/soffice.exe" for name in ("PROGRAMFILES", "PROGRAMFILES(X86)")]
        return next((str(path) for path in candidates if path.is_file()), None)

    def ensure_office(self):
        tool = self.office_tool()
        if tool:
            return tool
        if "libreoffice" in self._failures:
            raise self._failures["libreoffice"]
        if not self.auto_install:
            raise self._failure("libreoffice", "automatic installation is disabled (or this is a dry run)")
        command = None
        if sys.platform == "darwin" and (manager := shutil.which("brew")):
            command = [manager, "install", "--cask", "libreoffice"]
        elif os.name == "nt" and (manager := shutil.which("winget")):
            command = [manager, "install", "--id", "TheDocumentFoundation.LibreOffice", "--exact",
                       "--silent", "--disable-interactivity", "--accept-package-agreements",
                       "--accept-source-agreements"]
        elif sys.platform.startswith("linux") and hasattr(os, "geteuid") and os.geteuid() == 0:
            for name, args in (("apt-get", ["install", "-y", "libreoffice"]),
                               ("dnf", ["install", "-y", "libreoffice"]),
                               ("apk", ["add", "libreoffice"])):
                if manager := shutil.which(name):
                    command = [manager, *args]
                    break
        if not command:
            raise self._failure("libreoffice", "no supported non-interactive package manager with "
                                "installation permissions; install LibreOffice or export a modern Office file")
        sys.stderr.write("parser: installing LibreOffice with the system package manager\n")
        try:
            self._run(command, timeout=OFFICE_INSTALL_TIMEOUT)
            tool = self.office_tool()
            if not tool:
                raise RuntimeError("installation finished but LibreOffice was not found")
            self._run([tool, "--version"], timeout=15)
        except RuntimeError as error:
            raise self._failure("libreoffice", str(error)) from error
        self.events.append({"backend": "libreoffice", "status": "installed", "tool": tool})
        sys.stderr.write("parser: LibreOffice ready\n")
        return tool
