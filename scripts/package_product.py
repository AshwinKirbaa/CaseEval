from pathlib import Path
import zipfile,hashlib
root=Path("dsia-product").resolve()
out=Path("outputs/dsia-4.0-product.zip").resolve()
roots=("backend","frontend","vendor","examples","scripts","tests")
files=["README.md","ARCHITECTURE.md","TEST_RESULTS.md","pyproject.toml","requirements.txt","requirements-tested.txt",".env.example",".gitignore","setup.ps1","start.ps1"]
skip={".next","node_modules","__pycache__",".git",".venv",".dsia"}
with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED,compresslevel=5) as archive:
    for filename in files:archive.write(root/filename,"dsia-product/"+filename)
    for folder in roots:
        for path in sorted((root/folder).rglob("*")):
            if path.is_file() and not skip.intersection(path.relative_to(root).parts) and path.suffix not in {".pyc",".tsbuildinfo"}:archive.write(path,"dsia-product/"+path.relative_to(root).as_posix())
with zipfile.ZipFile(out) as archive:
    assert archive.testzip() is None
    names=set(archive.namelist())
    required={"dsia-product/backend/dsia_product/api.py","dsia-product/frontend/app/page.tsx","dsia-product/frontend/package-lock.json","dsia-product/vendor/dsia31/generator/standalone.py","dsia-product/vendor/dsia31/verification/qualify.py","dsia-product/tests/test_smoke.py","dsia-product/start.ps1","dsia-product/README.md","dsia-product/TEST_RESULTS.md"}
    assert required<=names
    assert not any(any(part in skip for part in name.split("/")) for name in names)
    assert not any(name.endswith("/output.csv") or name.endswith("/local-verdicts.csv") for name in names)
print("Package entries:",len(names))
print("Size:",out.stat().st_size,"bytes")
print("SHA-256:",hashlib.sha256(out.read_bytes()).hexdigest())
