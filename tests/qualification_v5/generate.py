import json,tempfile
from pathlib import Path
from dsia_product.service import Service
source=Path(".dsia/qualification_v5/caseeval5-new-source")
out={}
with tempfile.TemporaryDirectory() as temp:
    service=Service(temp)
    for folder in sorted(source.iterdir()):
        project=service.create(folder.name,problem_path=str((folder/"problem.md").resolve()),dataset=str(folder.resolve()))
        run=service.start(project["id"],background=False)
        assert run["status"]=="completed",run
        out[folder.name]=service.store.results(run["id"])
        print(folder.name,run["counts"],"provider calls",len(service.store.usage(project["id"])))
Path(".dsia/qualification_v5/caseeval5-generated.json").write_text(json.dumps(out,indent=2),encoding="utf-8")
