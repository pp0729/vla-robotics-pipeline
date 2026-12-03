"""Prepare approved code for a disconnected training host, observe it, or stage a new private checkout."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid

import pipeline_evidence as evidence
import run_provenance

TOOLS = Path(__file__).resolve().parent
TOOL_FILES = {"server_handoff.py":Path(__file__).resolve(), "pipeline_evidence.py":Path(evidence.__file__).resolve(),
             "run_provenance.py":Path(run_provenance.__file__).resolve()}
PROJECTS = {"xr", "groot"}
OID = re.compile(r"[0-9a-f]{40}")
ENV = {"PATH":os.defpath, "HOME":"/nonexistent", "GIT_CONFIG_NOSYSTEM":"1", "GIT_CONFIG_GLOBAL":"/dev/null",
       "GIT_OPTIONAL_LOCKS":"0", "GIT_NO_LAZY_FETCH":"1", "GIT_NO_REPLACE_OBJECTS":"1",
       "GIT_TERMINAL_PROMPT":"0", "GIT_ALLOW_PROTOCOL":"file", "LC_ALL":"C.UTF-8"}
need = evidence.need


def git(root, *args):
    return subprocess.check_output(["git","--no-optional-locks","-c","core.hooksPath=/dev/null",
                                   "-c","core.fsmonitor=false","-c","gc.auto=0","-c","submodule.recurse=false",
                                   "-C",str(root),*map(str,args)],env=ENV)


def new_directory(path, protected=()):
    path = path.absolute()
    evidence.safe_parts(path)
    need(path.parent.resolve(strict=True) == path.parent, "select a real parent directory")
    need(not any(path.is_relative_to(Path(root).absolute()) for root in protected), "output overlaps a source or input directory")
    path.mkdir(mode=0o700)
    return path


def copy_at(source, oid, dest):
    need(source.is_absolute() and source.resolve(strict=True)==source and OID.fullmatch(oid), "invalid repository or commit")
    git(dest.parent, "clone","-q","--template=","--no-checkout","--no-local","--no-tags","--",source,dest)
    git(dest,"remote","remove","origin")
    # Local clones normally copy only branch tips. The enrolment commit may originate from a non-default review ref.
    git(dest,"-c","fetch.fsckObjects=true","fetch","-q","--no-tags","--no-recurse-submodules",source,oid)
    git(dest,"switch","-q","--detach",oid)
    need(git(dest,"rev-parse","HEAD").decode().strip()==oid, "clone identity differs")


def prepare(args):
    # These source management helpers remain exclusively on the workstation.
    from external_update import source_head
    from station_delivery import source_gate
    m = args.management.resolve(strict=True)
    template = evidence.load(args.template or m/"docs/SERVER_FINGERPRINT_PLAN.json")
    need(set(template["repos"]) == PROJECTS, "training plan must define XR and GR00T")
    selected = set(args.project or PROJECTS)
    plan = dict(template)
    plan["repos"] = {k:template["repos"][k] for k in sorted(selected)}
    if plan.get("ar5_adapter_repo") not in selected:
        plan.pop("ar5_adapter_repo",None)
    plan["commits"] = {key:source_head(m,key)["base_commit"] for key in selected}
    info = {"schema":"vla-server-handoff/1","release":None,"reviews":{},"parents":{},"commits":plan["commits"]}
    need(bool(args.release)==bool(args.sha256), "supply release ZIP and independently approved SHA together")
    out = new_directory(args.out,[m/"managed-repos",m/"protection",m/"archive"])
    with tempfile.TemporaryDirectory(prefix="vla-training-ref-") as tmp:
        local = {}
        if args.release:
            manifest = evidence.manifest_of(args.release, args.sha256)
            reviewed = source_gate(m,manifest)
            need(set(manifest["commits"]) <= PROJECTS and set(reviewed) == set(manifest["commits"]), "each released project requires accepted review")
            need(set(manifest["commits"]) & selected, "release has no approved code for selected server roles")
            info["release"] = plan["release_sha256"] = args.sha256
            info["release_commits"] = manifest["commits"]
            info["manifest_sha256"] = evidence.sha(evidence.canonical(manifest) + b"\n")
            info["module_sha256"] = {n:v["sha256"] for n,v in manifest["files"].items() if n.split("/",1)[0] in selected}
            for key in sorted(set(manifest["commits"]) & selected):
                commit = manifest["commits"][key]
                need(commit==plan["commits"][key] and len(reviewed[key])==1,"stale or ambiguous project in release")
                task,rid = next(iter(reviewed[key].items()))
                proof = evidence.load(m/"local-audit/external-updates"/rid/"ACCEPTED.json")
                need(proof["parent"] and OID.fullmatch(proof["parent"]) and proof["commit"]==commit, "invalid acceptance")
                info["parents"][key] = proof["parent"]
                info["reviews"][key] = rid
                plan["repos"][key] = sorted(set(plan["repos"][key]) |
                                            {p.split("/",1)[1] for p in manifest["files"] if p.startswith(key+"/")})
                git(m/"managed-repos"/key,"bundle","create",out/(key+".bundle"),"refs/heads/review/"+task,"^"+proof["parent"])
        for key, commit in plan["commits"].items():
            checkout = Path(tmp)/key
            copy_at(m/"managed-repos"/key,commit,checkout)
            local[key] = str(checkout)
        evidence.output(out/"plan.json", plan)
        fp = evidence.fingerprint(plan, evidence.Scope(local))
        need(all(v["status"]=="measured" for v in fp["observations"].values()), "reference checkout not eligible")
        evidence.output(out/"reference.json", fp)
    # The reference receipt sealed all source observations while its scratch checkouts existed.
    for path in list(evidence.READ_STAMPS):
        if path.is_relative_to(tmp):
            del evidence.READ_STAMPS[path]
    info["files"] = {p.name:evidence.read_file(p) for p in sorted(out.iterdir())}
    info["tools"] = {n:evidence.read_file(TOOL_FILES[n]) for n in TOOL_FILES}
    evidence.output(out/"handoff.json",info)
    print(json.dumps({"directory":str(out),"handoff_sha256":evidence.read_file(out/"handoff.json"),"commits":info["commits"]},sort_keys=True))
    return 0


def packet(root, expected):
    root = root.absolute()
    manifest = root/"handoff.json"
    need(evidence.HEX.fullmatch(expected) and evidence.read_file(manifest)==expected,"handoff digest differs from approved digest")
    info = evidence.load(manifest)
    need(info["schema"]=="vla-server-handoff/1" and bool(info["commits"]) and set(info["commits"]) <= PROJECTS and set(info["parents"]) <= set(info["commits"]),"incomplete handoff")
    allowed = {"plan.json","reference.json"} | {k+".bundle" for k in info["parents"] if k in PROJECTS}
    need(set(info["files"])==allowed and {p.name for p in root.iterdir()}==allowed|{"handoff.json"},"unexpected packet members")
    need(all(evidence.read_file(root/n)==h for n,h in info["files"].items()), "handoff contents drift")
    need(set(info["tools"])==set(TOOL_FILES) and
         all(evidence.read_file(TOOL_FILES[n])==h for n,h in info["tools"].items()), "measurement tools differ")
    return root,info


def observe_code(pack,roots,out):
    plan = evidence.load(pack/"plan.json")
    actual = evidence.fingerprint(plan,evidence.Scope(roots))
    evidence.output(out/"code.json",actual)
    result = evidence.compare(evidence.load(pack/"reference.json"),actual)
    evidence.output(out/"compare.json",result)
    return 1 if "mismatch" in result.values() else 2 if "missing" in result.values() else 0


ENV_SCRIPT = """
import importlib.metadata as md, json, sys, sysconfig
paths = set(sysconfig.get_paths()[k] for k in ('platlib','purelib'))
wanted = {'torch','transformers','torchvision','av','numpy','pyarrow','safetensors','lerobot','accelerate'}
found = {}
for dist in md.distributions(path=sorted(paths)):
    name = (dist.metadata.get('Name') or '').lower()
    if name in wanted: found[name] = dist.version
print(json.dumps({'interpreter':sys.executable,'python':sys.version.split()[0], 'packages':found, 'requested':sorted(wanted)}))
"""


def observe(args):
    pack,_ = packet(args.packet,args.sha256)
    roots = evidence.load(args.roots)
    out = new_directory(args.out,[pack,*evidence.Scope(roots).roots.values()])
    code = observe_code(pack,roots,out)
    if args.inventory:
        inv = evidence.load(args.inventory)
        scope = evidence.Scope(roots)
        result = {}
        for kind,value in inv.items():
            try:
                if kind=="batch":
                    measured = evidence.dataset(scope,value)
                elif kind=="checkpoint":
                    measured = evidence.checkpoint(scope,value)
                elif kind=="base_weights":
                    measured = evidence.weight_files(scope,value)
                elif kind=="python":
                    if isinstance(value, str):
                        value = {"executable":value,"required":{}}
                    required = value.get("required",{})
                    need(isinstance(required,dict) and all(isinstance(v,str) or v is None for v in required.values()),
                         "required packages map names to exact versions or null")
                    exe = Path(value["executable"])
                    need(exe.is_absolute() and exe.name in ("python","python3") and exe.parent.name=="bin", "select approved environment Python")
                    evidence.safe_parts(exe)
                    # -I -S avoids editable-install hooks, user code, packages and user sitecustomize.
                    real = exe.resolve(strict=True)
                    need(real.parent == exe.parent.resolve(strict=True) and real.is_file(),"expected interpreter inside selected bin")
                    measured = json.loads(subprocess.check_output([str(exe),"-I","-S","-B","-c",ENV_SCRIPT],env={"PATH":os.defpath},timeout=30))
                else:
                    raise ValueError("unknown inventory field")
                status = "measured"
                if kind=="python":
                    need(set(required) <= set(measured["requested"]), "unsupported package key")
                    measured["absent_in_environment"] = sorted(set(measured["requested"])-set(measured["packages"]))
                    measured["required_by_plan"] = required
                    measured["missing_required"] = sorted(set(required)-set(measured["packages"]))
                    measured["version_mismatch"] = sorted(k for k,v in required.items() if v is not None
                                                         and k in measured["packages"] and v!=measured["packages"][k])
                    if measured["version_mismatch"]: status = "invalid"
                    elif measured["missing_required"]: status = "missing"
                result[kind] = {"status":status,"id":evidence.identity(measured),"details":measured}
            except (evidence.Missing, FileNotFoundError):
                result[kind] = {"status":"missing"}
            except (ValueError,OSError,subprocess.SubprocessError) as error:
                result[kind] = {"status":"invalid","reason":str(error)}
        evidence.output(out/"inventory.json",result)
        if any(v["status"]=="invalid" for v in result.values()): code=1
        if code==0 and any(v["status"]=="missing" for v in result.values()): code=2
    print(json.dumps({"checks_directory":str(out),"exit":code,"inventory_requested":bool(args.inventory)}))
    return code


def stage(args):
    pack,info = packet(args.packet,args.sha256)
    need(info["release"] and info["reviews"],"measurement-only packet cannot be staged")
    roots = evidence.Scope(evidence.load(args.roots)).roots
    # A fresh destination is reserved. A failed attempt leaves no READY.json and no active reference.
    out = new_directory(args.out,[pack,*roots.values()])
    staged = {}
    for key, oid in sorted(info["commits"].items()):
        if key not in roots or not roots[key].is_dir():
            raise evidence.Missing("server checkout is missing: " + key)
        parent = info["parents"].get(key,oid)
        candidate = out/key
        current = git(roots[key],"rev-parse","HEAD").decode().strip()
        need(current in (parent,oid), "server predecessor differs; supply approved predecessor, or stage missing releases in order")
        selected = evidence.load(pack/"plan.json")["repos"][key]
        need(not git(roots[key],"--literal-pathspecs","status","--porcelain","--untracked-files=normal","--",*selected),
             "declared predecessor has a dirty selected source; preserve it before enrolment")
        copy_at(roots[key],current,candidate)
        if key in info["parents"]:
            bundle = pack/(key+".bundle")
            entries = git(candidate,"bundle","list-heads",bundle).decode().splitlines()
            need(len(entries)==1 and entries[0].split()[0]==oid, "unexpected bundle target")
            git(candidate,"bundle","verify",bundle)
            if current!=oid:
                git(candidate,"-c","fetch.fsckObjects=true","fetch","-q","--no-tags","--no-recurse-submodules",bundle,entries[0].split()[1])
                need(git(candidate,"rev-list","--parents","-1",oid).decode().split()==[oid,parent], "unexpected update parent")
                git(candidate,"switch","-q","--detach",oid)
        staged[key]=str(candidate)
    code = observe_code(pack,staged,out)
    need(code==0, "candidate checkout differs from expected release")
    evidence.output(out/"roots.json",staged)
    event_id = uuid.uuid4().hex
    event = {"id":event_id,"operation":"stage-training-slot","to":info["release"],"commits":info["release_commits"],
             "manifest_sha256":info["manifest_sha256"],"slot":str(out),"selected_commits":info["commits"]}
    evidence.output(out/"install-state.json",{"events":[event]})
    evidence.output(out/"READY.json",{"installation_receipt":event_id,"handoff_sha256":args.sha256,"release_sha256":info["release"],
                                      "commits":info["commits"],"reviews":info["reviews"],
                                      "code_sha256":evidence.read_file(out/"code.json"),"scope":"disk source only"})
    print(str(out/"READY.json"))
    return 0


def attest(pack, trusted_sha, slot, run_directory, role, modules, input_digests):
    """Invoke inside the actual job after importing explicitly required modules and before producing samples."""
    pack,info = packet(Path(pack), trusted_sha)
    slot = Path(slot).absolute()
    ready = evidence.load(slot/"READY.json")
    event, = evidence.load(slot/"install-state.json")["events"]
    need(ready["handoff_sha256"]==trusted_sha and ready["commits"]==info["commits"] and
         event["slot"]==str(slot) and event["id"]==ready["installation_receipt"] and
         event["to"]==info["release"]==ready["release_sha256"] and event["manifest_sha256"]==info["manifest_sha256"]
         and event["commits"]==info["release_commits"], "installation and intended release differ")
    # Recheck the selected entrypoints as well as the module actually imported by this process.
    plan = evidence.load(pack/"plan.json")
    actual = evidence.fingerprint(plan,evidence.Scope({k:str(slot/k) for k in info["commits"]}))
    need(all(x=="match" for x in evidence.compare(evidence.load(pack/"reference.json"),actual).values()),
         "staged checkout drift or missing source")
    expected = {name:{"path":path,"sha256":info["module_sha256"][path]} for name,path in modules.items()}
    report = run_provenance.attest_modules(slot,info["release"],event["id"],Path(run_directory).name,role,expected,input_digests=input_digests)
    evidence.recheck()
    return run_provenance.save_attestation(Path(run_directory),report)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    sub=cli.add_subparsers(dest="cmd",required=True)
    p=sub.add_parser("prepare")
    p.add_argument("--management",type=Path,default=TOOLS.parent)
    p.add_argument("--template",type=Path)
    p.add_argument("--project",choices=sorted(PROJECTS),action="append",help="limit intended server roles, e.g. groot for historical training-only layout")
    p.add_argument("--release",type=Path)
    p.add_argument("--sha256")
    p.add_argument("--out",type=Path,required=True)
    for name in ("observe","stage"):
        p=sub.add_parser(name)
        p.add_argument("packet",type=Path)
        p.add_argument("sha256")
        p.add_argument("roots",type=Path)
        p.add_argument("--out",type=Path,required=True)
        if name=="observe":p.add_argument("--inventory",type=Path)
    args=cli.parse_args()
    return {"prepare":prepare,"observe":observe,"stage":stage}[args.cmd](args)

if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (evidence.Missing,FileNotFoundError) as exc:
        print("MISSING:",exc,file=sys.stderr)
        raise SystemExit(2)
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        print("REFUSED:",exc,file=sys.stderr)
        raise SystemExit(1)
