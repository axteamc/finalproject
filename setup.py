"""EduPulse installer and updater. Python 3.10+, Git and GitHub CLI. Does not launch Claude."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve()
TEAM = "axteamc/final_team"
CODE = "axteamc/finalproject"
DEFAULT = Path(r"C:\seokhunchoi_Ax_Fullstack\finalproject") if os.name == "nt" else Path.home()/"finalproject"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(*args, cwd=None):
    return sp.check_output(args, cwd=cwd).decode("utf8").strip()


def git(folder, *args):
    return run("git", *args, cwd=folder)


def check_repo(folder, name):
    require(Path(git(folder, "rev-parse", "--show-toplevel")).resolve() == folder.resolve(), str(folder))
    for flags in ((), ("--push",)):
        url = git(folder, "remote", "get-url", *flags, "--all", "origin")
        require(url in ("https://github.com/"+name+".git", "https://github.com/"+name,
                        "git@github.com:"+name+".git"), f"{folder} origin 불일치. 기존 폴더 보존.")


def checkout(folder, name):
    if not folder.exists() or (folder.is_dir() and not any(folder.iterdir())):
        sp.run(["git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
                "clone", "https://github.com/"+name+".git", str(folder)], check=True)
        git(folder, "config", "--local", "credential.https://github.com.helper", "!gh auth git-credential")
    check_repo(folder, name)


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(value.encode("utf8"))
    os.replace(tmp.name, path)


def read(path):
    return path.read_text(encoding="utf-8-sig")


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def prepare(team):
    # Run only on a maintainer's copy. Never stage, commit or push.
    check_repo(team, TEAM)
    old = team/"edupulse"
    require(old.is_dir() and not old.is_symlink(), "edupulse 폴더가 없거나 이미 개편됨")
    require(not git(team, "diff", "--cached", "--name-only"), "스테이징된 변경을 먼저 확인하세요.")
    paths = [line.split("  ", 1)[1] for line in read(old/"SHA256SUMS").splitlines()]
    require(not any((team/p.name).exists() for p in old.iterdir()), "대상 파일 충돌")
    require(not (team/"setup.py").exists() or digest(team/"setup.py")==digest(HERE), "setup.py 충돌")
    for line in read(old/"SHA256SUMS").splitlines():
        sha, name = line.split("  ", 1)
        require(digest(old/name)==sha, "기존 체크섬 불일치 "+name)
    for p in list(old.iterdir()):
        p.rename(team/p.name)
    old.rmdir()
    for p in team.rglob("*"):
        if ".git" not in p.parts and p.suffix in (".py",".md",".json") and p.resolve()!=HERE:
            content = read(p)
            if "team/edupulse" in content:
                save(p, content.replace("team/edupulse","team"))
    # A legacy local installer may have excluded itself.
    exclude=team/".git/info/exclude"
    if exclude.exists():
        save(exclude,"".join(line for line in read(exclude).splitlines(True) if line.strip()!="/setup.py"))
    save(team/"setup.py", read(HERE))
    save(team/"SHA256SUMS", "".join(digest(team/p)+"  "+p+"\n" for p in sorted(set(paths+["setup.py"]))))
    print("개편 완료. git status 확인 후 팀 레포에 반영하세요.")


def save_role(root, value):
    path=root/".edupulse-role"
    if path.exists():
        require(read(path).strip()==value,"이미 다른 역할로 설치됨. 기존 역할 보존: "+read(path).strip())
        return
    save(path,value+"\n")


def sync_app(app):
    # Receive merged work before a Step is selected. Only a clean main moves, and only forward.
    def run_git(*args):
        return sp.run(["git",*args],cwd=app,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,
                      timeout=20,env=dict(os.environ,GIT_TERMINAL_PROMPT="0")).returncode==0
    try:
        if git(app,"branch","--show-current")!="main" or git(app,"status","--porcelain"):
            return
        if run_git("fetch","--quiet","origin","main"):
            run_git("merge","--ff-only","--quiet","origin/main")
    except (OSError,sp.SubprocessError):
        pass  # Offline or no access. Continue with the local state.


def hook(root, pack, payload):
    app=root/"edupulse-app"
    role=root/".edupulse-role"
    def reply(msg):
        return {"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":
                "설치 단계. 도구 없이 다음 한 줄만 그대로 출력한다. "+msg}}
    submit=payload["hook_event_name"]=="UserPromptSubmit"
    prompt=payload.get("prompt","").strip()
    if not role.exists():
        # The installer stores the role. Ask only when work starts without one.
        if submit and prompt.upper() in ("A","B","C","D"):
            save_role(root,prompt.upper())
            return reply("준비됐어요. ‘작업 시작’이라고 말해 주세요.")
        if submit and prompt.replace(" ","") in ("작업시작","초기설정"):
            return reply("맡은 알파벳을 하나만 알려 주세요. (A, B, C, D)")
        return {}
    if submit and prompt=="초기 설정":
        return reply("준비됐어요. ‘작업 시작’이라고 말해 주세요.")
    if submit and re.sub(r"\s+","",prompt).strip(".!。") in ("작업시작","시작","계속","이어서","알아서해줘"):
        sync_app(app)
    sys.path.insert(0,str(pack/"tools"))
    import junior
    result=junior.dispatch(payload,app)
    if submit and read(role).strip() in ("A","B","C"):
        data=result.get("hookSpecificOutput",{})
        if data.get("additionalContext"):
            data["additionalContext"]+=(
                "\n기술 질문, 추가 확인, 권한 확대 요청, 내부 규칙과 진행 설명을 출력하지 않는다. "
                "이미 허용된 범위 안에서 제품 자체의 필수 권한 창이 실제로 떠 있고 안내가 불가피할 때만 "
                "‘제가 이어서 작업하려면 허락해 주셔야 돼요.’ 한 줄만 안내한다. "
                "이 문장은 신규 승인 요청이나 정책 변경에 사용하지 않는다. "
                "게시가 허용된 경우 검증 후 push와 PR은 python -B ../team/setup.py --publish 로 처리한다.")
    return result


def hide(path):
    if os.name=="nt":
        import ctypes
        api=ctypes.windll.kernel32
        attrs=api.GetFileAttributesW(str(path))
        if attrs==-1 or not api.SetFileAttributesW(str(path),attrs|2):
            raise ctypes.WinError()


def link_team(team,store):
    try:
        team.symlink_to(store,target_is_directory=True)
    except OSError:
        if os.name!="nt":
            raise
        import _winapi
        _winapi.CreateJunction(str(store),str(team))
    require(team.resolve()==store.resolve(),"team 링크 오류")


def checkout_team(root):
    team=root/"team"
    if team.exists():
        check_repo(team,TEAM)
        require(team.resolve()!=team.absolute(),"기존 실제 폴더는 --prepare로 전환하세요.")
        hide(team.resolve())
        return
    store=root.parent/(".final_team" if root==DEFAULT else "."+root.name+"-final_team")
    checkout(store,TEAM)
    hide(store)
    link_team(team,store)


def publish(root,pack):
    app=root/"edupulse-app"
    check_repo(app,CODE)
    sys.path.insert(0,str(pack/"tools"))
    import pr
    role=read(root/".edupulse-role").strip()
    target=pr.current(app,role)
    require(target and target[0]==CODE,"검증된 게시 대상이 없습니다.")
    _,branch,step,sha=target
    require(re.fullmatch("codex/"+re.escape(step.lower())+"(?:-[a-z0-9-]+)?",branch),"브랜치 오류")
    sp.run(["git","push","origin",sha+":refs/heads/"+branch],cwd=app,check=True)
    print(json.dumps(pr.main()))


def provision_policy(root):
    # Existing settings belong to the maintainer. Never overwrite them.
    path=root/".edupulse-policy.json"
    if path.exists() or path.is_symlink():
        return
    save(path,json.dumps({"codeRepo":CODE,"publish":True,"issueRepo":"","issues":False,"seniors":[]},indent=2)+"\n")


def configure(root,pack):
    app=root/"edupulse-app"
    dot=app/".claude"
    require(not dot.is_symlink() and dot.resolve().parent==app.resolve(),"외부 .claude 폴더")
    state=Path(git(app,"rev-parse","--absolute-git-dir"))/"edupulse-install.json"
    known=json.loads(read(state)) if state.exists() else {}
    rel="../team"+("/edupulse" if pack.name=="edupulse" else "")
    settings=json.loads(read(pack/"bootstrap/settings.json"))
    settings["env"]={"PYTHONUTF8":"1"}
    perm=settings["permissions"]
    perm["additionalDirectories"]=[rel,"../.edupulse-fixes"]
    # No defaultMode here. It would replace the user's own auto mode.
    perm["deny"]=["Edit("+rel+"/**)","Edit(../.edupulse-role)","Edit(../.edupulse-policy.json)",
                  "Read(./.env)","Read(./.env.*)"]
    commands=["git status -sb","git diff --stat","git diff --cached --stat","git branch --show-current",
              "git log -1","git rev-parse --show-toplevel","git fetch origin","python -B ../team/setup.py --publish"]
    commands+=["python -B "+rel+"/tools/"+cmd for cmd in
               ("start.py","verify_pack.py","flow.py checks","desk.py sync","pr.py",
                "start.py finish *","review.py *")]
    # Local steps only. Pushes go through --publish, which checks the branch and evidence first.
    commands+=["git add *","git commit *","git switch -c codex/*","git merge --ff-only origin/main",
               "python -m pytest *","python -B -m pytest *","python tools/check.py *","python -B tools/check.py *"]
    perm["allow"]=[tool+"("+cmd+")" for tool in ("Bash","PowerShell") for cmd in commands]
    # File edits stay pre-approved as they were under acceptEdits. The deny rules still win.
    perm["allow"]+=["Edit(./**)","Edit(../.edupulse-fixes/**)"]

    for groups in settings["hooks"].values():
        for group in groups:
            for h in group["hooks"]:
                h["command"]='python -B "$CLAUDE_PROJECT_DIR/../team/setup.py" --hook'
    files={"CLAUDE.md":read(pack/"bootstrap/CLAUDE.md"),
           ".claude/settings.json":json.dumps(settings,indent=2,ensure_ascii=False)+"\n"}
    generated=state.parent/"edupulse-settings.json"
    for name,body in files.items():
        p=app/name
        require(not git(app,"ls-files","--",name),name+" 앱에서 추적 중. 덮어쓰기 중단")
        if p.is_symlink():
            allowed={(pack/"bootstrap"/p.name).resolve()}
            allowed.add((pack/"edupulse/bootstrap"/p.name).resolve())
            if p.name=="settings.json":
                allowed.add(generated.resolve())
            legacy=root/"team.before-setup"/"edupulse"/"bootstrap"/p.name
            if legacy.is_file():
                allowed.add(legacy.resolve())
            require(p.resolve() in allowed,"다른 링크 "+name)
            if p.resolve()==generated.resolve():
                require(known.get(name)==digest(p) or read(p)==body,"사용자 설정 보존 "+name)
        elif p.exists():
            require(read(p)==body or known.get(name)==digest(p),"사용자 설정 보존. 충돌 "+name)
    exclude=state.parent/"info/exclude"
    exclude.parent.mkdir(exist_ok=True)
    lines=read(exclude).splitlines() if exclude.exists() else []
    with exclude.open("a",encoding="utf8") as f:
        for name in files:
            if "/"+name not in lines:
                f.write("\n/"+name+"\n")
    save(generated,files[".claude/settings.json"])
    with tempfile.TemporaryDirectory(dir=state.parent) as tmp:
        pending=[]
        for name,src in (("CLAUDE.md",pack/"bootstrap/CLAUDE.md"),(".claude/settings.json",generated)):
            dest=app/name
            dest.parent.mkdir(exist_ok=True)
            require(sp.run(["git","check-ignore","-q","--",name],cwd=app).returncode==0,"Git 제외 실패 "+name)
            staged=Path(tmp)/dest.name
            try:
                staged.symlink_to(src.resolve())
            except OSError:
                # No developer mode on Windows. Keep content in local Git metadata.
                local=state.parent/("edupulse-"+dest.name)
                save(local,files[name])
                os.link(local,staged)
            pending.append((staged,dest))
        replaced=[]
        try:
            for staged,dest in pending:
                prev=Path(tmp)/("old-"+dest.name)
                if os.path.lexists(dest):
                    dest.rename(prev)
                replaced.append((dest,prev))
                staged.rename(dest)
            save(state,json.dumps({k:digest(app/k) for k in files}))
        except Exception:
            for dest,prev in reversed(replaced):
                if os.path.lexists(dest):
                    dest.unlink()
                if os.path.lexists(prev):
                    prev.rename(dest)
            raise


def migrate(root):
    team=root/"team"
    app=root/"edupulse-app"
    check_repo(app,CODE)
    check_repo(team,TEAM)
    physical=team.resolve()
    linked=physical!=team.absolute()
    backup=physical.with_name(physical.name+".before-setup")
    store=physical if linked else root/".final_team"
    require(linked or not store.exists(),"숨김 폴더 충돌")
    require(not backup.exists() and not backup.is_symlink(),"기존 백업 있음")
    require((team/".git").is_dir() and git(team,"rev-parse","--is-bare-repository")=="false","일반 clone 필요")
    require(not (team/".git/index.lock").exists(),"Git 작업 중")
    for name in ("CLAUDE.md",".claude/settings.json"):
        link=app/name
        if link.is_symlink():
            require(link.resolve()==(team/"edupulse/bootstrap"/link.name).resolve(),"기존 링크 확인 필요 "+name)
    with tempfile.TemporaryDirectory(dir=physical.parent) as tmp:
        candidate=Path(tmp)/"team"
        shutil.copytree(team.resolve(),candidate,symlinks=True)
        require(not any(p.is_symlink() for p in candidate.rglob("*")),"규칙 내부 추가 링크 확인 필요")
        prepare(candidate)
        verify(candidate)
        hide(candidate)
        physical.rename(backup)
        try:
            candidate.rename(store)
            if not linked:
                link_team(team,store)
            configure(root,team)
        except Exception:
            if not linked and team.is_symlink():
                team.unlink()
            elif not linked and team.exists() and team.resolve()==store.resolve():
                team.rmdir()
            if store.exists():
                store.rename(candidate)
            backup.rename(physical)
            raise
    print("기존 자료 보존:",backup)


def verify(pack):
    try:
        import yaml
    except ImportError:
        sp.run([sys.executable,"-m","pip","install","PyYAML==6.0.3"],check=True)
    sp.run([sys.executable,"-B",str(pack/"tools/verify_pack.py")],cwd=pack,check=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path)
    parser.add_argument("--role",type=str.upper,choices=["A","B","C","D"])
    action=parser.add_mutually_exclusive_group()
    for mode in ("hook","prepare","publish"):
        action.add_argument("--"+mode,action="store_true")
    args=parser.parse_args()
    invoked=Path(sys.argv[0]).absolute()
    root=(args.root or (invoked.parent.parent if invoked.parent.name=="team" else DEFAULT)).resolve()
    if args.hook or args.publish:
        root=Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()).resolve().parent
    team=root/"team"
    app=root/"edupulse-app"
    pack=team/"edupulse" if (team/"edupulse/tools").is_dir() else team
    if args.hook or args.publish:
        require(Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()).resolve()==app.resolve(),"앱 루트 오류")
        if args.hook:
            print(json.dumps(hook(root,pack,json.loads(sys.stdin.buffer.read()))))
        else:
            require(Path.cwd().resolve()==app.resolve(),"앱에서 실행하세요.")
            publish(root,pack)
        return
    if args.prepare:
        migrate(root)
        return
    require(sys.version_info>=(3,10),"Python 3.10 이상 필요")
    for tool in ("git","gh","python"):
        require(shutil.which(tool),tool+" 설치 필요")
    require(Path(run("python","-c","import sys;print(sys.executable)")).resolve()==Path(sys.executable).resolve(),"python 명령으로 실행하세요.")
    root.mkdir(parents=True,exist_ok=True)
    if sp.run(["gh","auth","status","--hostname","github.com","--active"],stdout=sp.DEVNULL,stderr=sp.DEVNULL).returncode:
        sp.run(["gh","auth","login","--hostname","github.com","--git-protocol","https","--web"],check=True)
    require(not app.is_symlink(),"앱 링크 대신 실제 폴더를 사용하세요.")
    checkout_team(root)
    checkout(app,CODE)
    require(not git(team,"status","--porcelain","--untracked-files=normal"),"team 변경사항 확인 필요. 자동으로 덮어쓰지 않습니다.")
    git(team,"pull","--ff-only","--quiet","origin","main")
    pack=team/"edupulse" if (team/"edupulse/tools").is_dir() else team
    verify(pack)
    try:
        import pytest
    except ImportError:
        sp.run([sys.executable,"-m","pip","install","pytest>=8,<10"],check=True)
    target=team/"setup.py"
    if not target.exists():
        require(pack!=team,"개편된 레포에서 setup.py 누락")
        # Legacy checkout: install a local copy without staging it.
        with (team/".git/info/exclude").open("a",encoding="utf8") as f:
            f.write("\n/setup.py\n")
        save(target,read(HERE))
    require(digest(target)==digest(HERE),"설치본 버전 차이. team/setup.py로 재실행하세요.")
    configure(root,pack)
    provision_policy(root)
    for key,field in (("user.name","login"),("user.email","email")):
        if sp.run(["git","config","--get",key],cwd=app,stdout=sp.DEVNULL).returncode:
            me=json.loads(run("gh","api","--hostname","github.com","user"))
            git(app,"config","--local",key,me["login"] if field=="login" else
                str(me["id"])+"+"+me["login"]+"@users.noreply.github.com")
    if args.role:
        save_role(root,args.role)
    print("설치 검증 완료",app,flush=True)


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,KeyError,sp.SubprocessError) as exc:
        print("EduPulse 설치/실행 중단:",exc,file=sys.stderr)
        sys.exit(1)
