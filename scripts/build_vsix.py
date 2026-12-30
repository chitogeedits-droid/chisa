"""Zero-dependency VS Code .vsix package builder for editors/vscode/."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parent.parent
EXT_DIR = ROOT / "editors" / "vscode"


def build_vsix(out_path: Path | None = None) -> Path:
    pkg = json.loads((EXT_DIR / "package.json").read_text(encoding="utf-8"))
    name = pkg["name"]
    version = pkg["version"]
    publisher = pkg["publisher"]
    display = pkg["displayName"]
    desc = pkg["description"]
    out = out_path or (ROOT / "dist" / f"{publisher}.{name}-{version}.vsix")
    out.parent.mkdir(parents=True, exist_ok=True)

    content_types = '''<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension=".json" ContentType="application/json"/>
  <Default Extension=".js" ContentType="application/javascript"/>
  <Default Extension=".md" ContentType="text/markdown"/>
  <Default Extension=".vsixmanifest" ContentType="text/xml"/>
</Types>
'''
    manifest = f'''<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Language="en-US" Id="{name}" Version="{version}" Publisher="{publisher}"/>
    <DisplayName>{display}</DisplayName>
    <Description xml:space="preserve">{desc}</Description>
    <Categories>Programming Languages</Categories>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code"/>
  </Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true"/>
  </Assets>
</PackageManifest>
'''

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("extension.vsixmanifest", manifest)
        for fp in sorted(EXT_DIR.rglob("*")):
            if fp.is_file() and fp.name != ".vscodeignore":
                rel = fp.relative_to(EXT_DIR).as_posix()
                zf.write(fp, f"extension/{rel}")
    return out


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    built = build_vsix(dest)
    print(built)
