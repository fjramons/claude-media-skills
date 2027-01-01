"""On-demand Drama 3 for Macs with Apple Silicon: audio.cpp's published Metal build plus the Q2_K package.

Everything goes to one folder of the plugin's cache, so `media-cleanup remove drama` frees it all.
Both files are pinned by SHA-256. On other systems the user installs it (references/drama3.md).
Standard library only.
"""
import hashlib
import os
import platform
import shutil
import subprocess
import tarfile

import cleanup

DIR = cleanup.CACHE / "drama3"
CLI = DIR / "audiocpp_cli"
_HF = "https://huggingface.co/Jmica/Drama-3-GGUF/resolve/060acc8e5d9e5d16baf647c775dfe1a1438f5f35/"
MODEL_NAME = "drama-3-backbone-8bit-experts-Q2_K.gguf"
MODEL = DIR / MODEL_NAME
MODEL_BYTES = 17053647360
MODEL_SHA = "5cb86588eff6404f4482830cfd3d69713f27115c02530a29f772535262fb7826"
CLI_URL = "https://github.com/0xShug0/audio.cpp/releases/download/v0.9.9/audio-v0.9.9-bin-macos-arm64-metal.tar.gz"
CLI_SHA = "bf02f66333e74a22cf30423e9780e4a00f6de9c61ca3236073895c3ef4098e25"
SIZE = "about 17 GB (the Q2_K model and the 44 MB audio.cpp program)"


def supported():
    return platform.system() == "Darwin" and platform.machine() == "arm64"


def installed():
    """The model gets its final name only after its checksum matched, so its presence is enough."""
    return supported() and CLI.is_file() and MODEL.is_file()


def _fetch(url, dst, sha=None):
    """Download to dst; an interrupted download continues where it stopped."""
    part = dst.with_name(dst.name + ".part")
    if not sha:  # without a checksum there is no way to know whether the part is complete
        part.unlink(missing_ok=True)
    r = subprocess.run(["curl", "-fL", "--proto", "=https", "--retry", "5", "--retry-delay", "5", "-sS", "-C", "-", "-o", str(part), url])
    if r.returncode and not (r.returncode in (22, 33) and part.exists() and sha):  # 22/33: nothing left to continue
        raise RuntimeError(f"download failed (curl {r.returncode}); repeat the command to continue it")
    if sha:
        h = hashlib.sha256()
        with open(part, "rb") as f:
            for block in iter(lambda: f.read(1 << 22), b""):
                h.update(block)
        if h.hexdigest() != sha:
            part.unlink()
            raise RuntimeError(f"{dst.name} does not match its published checksum; it was deleted")
    os.replace(part, dst)


def install(log):
    if not supported():
        raise RuntimeError("--install-drama is only for Macs with Apple Silicon; on other systems see references/drama3.md")
    if installed():
        return
    DIR.mkdir(parents=True, exist_ok=True)
    part = MODEL.with_name(MODEL_NAME + ".part")
    missing = 0 if MODEL.exists() else MODEL_BYTES - (part.stat().st_size if part.exists() else 0)
    if shutil.disk_usage(DIR).free < missing + 2e9:
        raise RuntimeError(f"not enough disk space: {missing / 1e9 + 2:.0f} GB free are needed")
    if not CLI.is_file():
        log("downloading audio.cpp (44 MB)...")
        tgz = DIR / "audio.cpp.tar.gz"
        _fetch(CLI_URL, tgz, CLI_SHA)
        with tarfile.open(tgz) as t:
            for name in ("LICENSE", "audiocpp_cli"):  # only these two files, written under fixed names
                m = next(x for x in t.getmembers() if x.isfile() and os.path.basename(x.name) == name and x.name.count("/") <= 1)
                out = DIR / ("LICENSE-audio.cpp" if name == "LICENSE" else name + ".part")
                with t.extractfile(m) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        os.chmod(DIR / "audiocpp_cli.part", 0o755)
        os.replace(DIR / "audiocpp_cli.part", CLI)
        tgz.unlink()
    for name in ("LICENSE", "NOTICE"):
        if not (DIR / name).exists():
            _fetch(_HF + name, DIR / name)
    if not MODEL.is_file():
        log(f"downloading {MODEL_NAME} (17 GB; if it is interrupted, repeat the command to continue)...")
        _fetch(_HF + MODEL_NAME, MODEL, MODEL_SHA)
    log("Drama 3 installed")
