"""Materialize only returned artifacts. Never follow a URL from generated text."""
from __future__ import annotations

import base64
import io
from datetime import datetime
from pathlib import Path
import re
import secrets
from urllib.parse import unquote
import unicodedata
import zipfile

import ledger as L

FILE_LIMIT = 64 * 1024 * 1024
BATCH_LIMIT = 256 * 1024 * 1024
MAX_FILES = 64
MAX_INLINE = 6400
LANG = dict(python="py", py="py", python3="py", javascript="js", js="js", typescript="ts",
            ts="ts", tsx="tsx", jsx="jsx", java="java", rust="rs", ruby="rb", go="go",
            cpp="cpp", c="c", csharp="cs", cs="cs", kotlin="kt", swift="swift", dart="dart",
            sql="sql", php="php", lua="lua", r="R", julia="jl", matlab="m", tex="tex",
            latex="tex", html="html", css="css", scss="scss", xml="xml", svg="svg",
            shell="sh", sh="sh", bash="sh", zsh="zsh", powershell="ps1", ps1="ps1",
            json="json", yaml="yaml", yml="yml", toml="toml", csv="csv", tsv="tsv",
            markdown="md", md="md", vue="vue", dockerfile="dockerfile", scala="scala",
            **{"c++":"cpp", "c#":"cs", "objective-c":"m"})
FENCE = re.compile(r"(?ms)^[ \t]{0,3}(`{3,}|~{3,})[ \t]*([^\r\n]*)\r?\n(.*?)^[ \t]{0,3}\1[ \t]*\r?$")
SANDBOX = re.compile(r"(?i)!?\[([^\]\r\n]*)\]\(\s*<?sandbox:(?:/|%2f)[^\r\n)]*?>?\s*\)")
RESERVED = re.compile(r"(?i)^(?:con|nul|aux|prn|clock\$|conin\$|conout\$|com[0-9¹²³]|lpt[0-9¹²³])(?:[ .]|$)")
ACTIVE = {".exe", ".dll", ".scr", ".pif", ".msi", ".cpl", ".lnk", ".url", ".scf",
          ".reg", ".com", ".hta", ".chm", ".jar", ".cmd", ".bat", ".vbs", ".wsf",
          ".application", ".appref-ms", ".library-ms", ".search-ms", ".settingcontent-ms"}


def filename(value, default="output.bin"):
    # Take only the leaf and disallow NTFS alternate streams, device names and bidi controls.
    raw = str(value or "").replace("\\", "/").rsplit("/", 1)[-1]
    raw = "".join(ch for ch in unicodedata.normalize("NFC", raw)
                  if not unicodedata.category(ch).startswith("C"))
    raw = re.sub(r"[^\w.\- +]", "_", raw).strip(". ") or default
    if RESERVED.match(raw):
        raw = "_" + raw
    if raw.lower() in ("desktop.ini", "autorun.inf") or Path(raw).suffix.lower() in ACTIVE:
        raw += ".txt"
    ext = Path(raw).suffix
    if len(ext) > 16:
        ext = ".bin"
    return Path(raw).stem[:94].strip(". ") + ext


def image_extension(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ""


def document_extension(data):
    """Recognize Office Open XML files even if an annotation has only an ID."""
    if data.startswith(b"%PDF-"):
        return ".pdf"
    if not data.startswith(b"PK\x03\x04"):
        return ""
    try:
        # Inspect the central directory only. Do not unpack or run the contents.
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for part, suffix in (("xl/workbook.xml", ".xlsx"), ("word/document.xml", ".docx"),
                                 ("ppt/presentation.xml", ".pptx")):
                if part in archive.NameToInfo:
                    return suffix
            return ".zip"
    except (zipfile.BadZipFile, NotImplementedError, UnicodeError):
        return ""


class Files:
    def __init__(self, workdir):
        self.parent = Path(workdir).resolve()
        self.directory = None
        self.items = []
        self.warnings = []
        self.used = 0
        self._names = set()

    def warn(self, message):
        if message not in self.warnings:
            self.warnings.append(message)

    def _open_directory(self):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(4)
        for i, (base, folder) in enumerate(((self.parent, "api-output"), (L.HOME, "outputs"))):
            try:
                root = base / folder
                if str(base).startswith("\\\\") or len(str(root)) > 196:
                    continue
                root.mkdir(exist_ok=True, parents=True)
                if root.resolve() != root or not root.is_dir():
                    continue
                path = root / stamp
                path.mkdir(exist_ok=False)
                if path.resolve() != path:
                    continue
                self.directory = path
                if i:
                    self.warn("Cannot write to this project. Files were saved to the local API in Codex folder.")
                return
            except OSError:
                continue
        raise L.PluginError("Could not create an output folder.")

    def capacity(self):
        available = min(FILE_LIMIT, BATCH_LIMIT - self.used)
        if len(self.items) >= MAX_FILES or available <= 0:
            raise L.PluginError("The file count or combined size limit was reached.")
        return available

    def save(self, name, data, kind="file"):
        if len(data) > self.capacity():
            raise L.PluginError("File too large to save.")
        if self.directory is None:
            self._open_directory()
        name = filename(name)
        image = image_extension(data)
        if image:
            kind = "image"
            if Path(name).suffix.lower() != image:
                name = Path(name).stem + image
        elif kind == "image":
            raise L.PluginError("Unrecognized image format.")
        elif kind == "file":
            suffix = Path(name).suffix.lower()
            detected = document_extension(data)
            if detected and (suffix in ("", ".bin", ".dat") or
                             (suffix == ".zip" and detected != ".zip")):
                name = Path(name).stem + detected
            ext = Path(name).suffix.lower()
            if ext == ".pdf":
                kind = "pdf"
            elif ext in (".xlsx", ".xls", ".xlsm", ".ods", ".csv", ".tsv"):
                kind = "spreadsheet"
            elif ext.lstrip(".") in LANG.values():
                kind = "code"
        stem, ext = Path(name).stem, Path(name).suffix
        stem = stem[:max(8, 243 - len(str(self.directory)) - len(ext))]
        for n in range(1, MAX_FILES + 2):
            target = self.directory / (stem + (f"-{n}" if n > 1 else "") + ext)
            if target.name.casefold() in self._names:
                continue
            if self.directory.resolve() != self.directory or target.resolve().parent != self.directory:
                raise L.PluginError("The destination changed. Saving stopped.")
            try:
                out = target.open("xb")
            except FileExistsError:
                continue
            try:
                with out:
                    out.write(data)
            except OSError:
                if target.is_file() and not target.is_symlink():
                    target.unlink(missing_ok=True)
                raise
            self._names.add(target.name.casefold())
            self.used += len(data)
            path = target.as_posix()
            # CommonMark angle brackets preserve paths containing spaces.
            destination = path.replace("%", "%25").replace("#", "%23")
            if any(c in destination for c in " ()"):
                destination = "<" + destination + ">"
            link = f"[{target.name}]({destination})"
            item = {"kind": kind, "name": target.name, "path": path,
                    "bytes": len(data), "link": link}
            if kind == "image":
                item["preview"] = "!" + link
            self.items.append(item)
            return
        raise L.PluginError("Could not allocate a new file name.")

    def attempt(self, operation, fallback):
        try:
            operation()
        except L.PluginError as exc:
            self.warn(str(exc))
        except (ValueError, OSError, KeyError, TypeError, AttributeError, RuntimeError, IndexError):
            self.warn(fallback)

    def image(self, b64):
        if not isinstance(b64, str) or not b64:
            raise L.PluginError("The image tool did not return an image.")
        if len(b64) > self.capacity() * 4 // 3 + 4:
            raise L.PluginError("Image too large to save.")
        data = base64.b64decode(b64, validate=True)
        self.save("image.png", data, "image")

    def source(self, text):
        for match in FENCE.finditer(text):
            info, code = match[2].strip(), match[3]
            if not code.strip():
                continue
            language = info.split()[0].lower() if info else ""
            suffix = LANG.get(language)
            custom = re.search(r"""(?:^|\s)(?:file|filename|title)=["']?([^"'\r\n]+?)["']?$""", info)
            if custom:
                name = filename(custom[1], "code.txt")
                if not Path(name).suffix:
                    name += "." + (suffix or "txt")
            elif suffix:
                name = "code." + suffix
            elif "." in language and language.rsplit(".", 1)[-1] in LANG.values():
                name = filename(info.split()[0])
            elif not language:
                name = "code.txt"
            elif re.fullmatch(r"[a-z][a-z0-9_+.-]{0,24}", language) and language not in ("text", "plain", "plaintext", "output"):
                name = "code." + language + ".txt"
            else:
                continue
            self.attempt(lambda: self.save(name, code.encode("utf-8"), "code"),
                         "Could not save a code block.")


def collect(result, client, workdir):
    files = Files(workdir)
    parts, containers, refs = [], {}, {}
    for item in result.get("output") or []:
        if not isinstance(item, dict):
            continue
        typ = item.get("type")
        if typ == "message" and item.get("role") == "assistant":
            for part in item.get("content") or []:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "refusal":
                    parts.append(str(part.get("refusal", "")))
                if part.get("type") != "output_text":
                    continue
                parts.append(str(part.get("text", "")))
                for ann in part.get("annotations") or []:
                    if not isinstance(ann, dict):
                        continue
                    t = ann.get("type")
                    cid, fid = ann.get("container_id"), ann.get("file_id")
                    if t == "container_file_citation" and isinstance(cid, str) and isinstance(fid, str):
                        refs[cid, fid] = ann.get("filename") or fid
                    elif t == "file_path" and isinstance(fid, str):
                        refs[None, fid] = ann.get("filename") or fid
        elif typ == "image_generation_call":
            files.attempt(lambda: files.image(item.get("result")), "Could not save the image.")
        elif typ == "code_interpreter_call":
            cid = item.get("container_id")
            if isinstance(cid, str):
                containers[cid] = True
            if item.get("status") in ("failed", "incomplete"):
                files.warn("The code interpreter did not finish.")
            for part in item.get("outputs") or []:
                if isinstance(part, dict) and part.get("type") == "image":
                    uri = str(part.get("url", ""))
                    if uri.startswith("data:image/") and ";base64," in uri:
                        files.attempt(lambda: files.image(uri.split(";base64,", 1)[1]),
                                      "Could not save the chart.")
    # Also fetch generated files not cited in the final message. Never fetch arbitrary URLs.
    def list_artifacts(cid):
        for entry in client.list_files(cid):
            fid, path = entry.get("id"), str(entry.get("path") or "")
            if not isinstance(fid, str) or not path or path.endswith("/"):
                continue
            if (cid, fid) not in refs or refs[cid, fid] == fid:
                refs[cid, fid] = path

    for cid in containers:
        files.attempt(lambda: list_artifacts(cid), "Could not retrieve the list of additional files.")
    for (cid, fid), name in refs.items():
        if len(files.items) >= MAX_FILES or files.used >= BATCH_LIMIT:
            files.warn("Some files were skipped because a storage limit was reached.")
            break
        files.attempt(lambda: files.save(name, client.download(cid, fid, files.capacity())),
                      f"Could not save {filename(name)}.")

    answer = "\n".join(parts).strip()
    if "sandbox:" in answer.lower():
        if not refs:
            files.warn("The API did not provide valid file references. Use only the saved links.")
        # Remote sandbox paths cannot be opened by the desktop app.
        answer = SANDBOX.sub(lambda m: m[1] or "File", answer)
        answer = re.sub(r"(?i)sandbox:/[^\s)>\]]+", lambda m: filename(unquote(m[0])), answer)
    files.source(answer)
    if len(answer) > MAX_INLINE:
        before = len(files.items)
        files.attempt(lambda: files.save("answer.md", answer.encode("utf-8"), "text"),
                      "Could not save the full response.")
        if len(files.items) > before:
            answer = answer[:1800] + "\n\n… The attached Markdown file contains the full response."
    if not answer and not files.items:
        files.warn("No text or files are available.")
    return {"answer": answer, "files": files.items, "warnings": files.warnings}
