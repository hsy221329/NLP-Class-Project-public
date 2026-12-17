"""Local game, offline by default. Optional keys stay in this process."""
from __future__ import annotations

import argparse
from http.client import HTTPConnection, HTTPException
from pathlib import Path
import re
import sys
import threading
import webbrowser

sys.path.insert(0,str(Path(__file__).resolve().parent))

from tabletop.cases import CASES,catalog,table_guides
from tabletop.common import ROOT, RUNTIME, digest, read_json, save_json
from tabletop.httpd import LocalServer
from tabletop.relay import LocalRoles
from tabletop.store import Store
from tabletop.agent import NATIVE


def launch_file(port):
    return RUNTIME/"launch"/f"{port}.json"


def web_catalog(scripts):
    # Local study material stays off the website even with --add-cases.
    order=("takeout","july21","awakening")
    hidden={"after_applause","weigh_house","jgv_full"}
    return {k:scripts[k] for k in dict.fromkeys((*order,*scripts)) if k in scripts and k not in hidden}


def same_launch(port, profile):
    """Only reopen our own process, in this workspace and with matching game options."""
    client=HTTPConnection("127.0.0.1",port,timeout=1.5)
    try:
        saved=read_json(launch_file(port))
        if not isinstance(saved,dict) or saved.get("profile")!=profile or not saved.get("run"):
            return False
        client.request("GET","/api/info")
        with client.getresponse() as response:
            return (response.status==200 and response.getheader("Server","").split(" ")[0]=="Table/3"
                    and response.getheader("X-Table-Run")==saved["run"])
    except (OSError,HTTPException,ValueError):
        return False
    finally:
        client.close()


def library(cases=None, add_cases=None,*,legacy=False):
    scripts=catalog(cases) if cases else catalog()
    guides=table_guides(scripts,cases or CASES)
    if add_cases:
        extra=catalog(add_cases)
        if not extra or set(extra)&set(scripts):
            raise ValueError("追加目录为空或案件代号与现有案件冲突。")
        scripts.update(extra)
        guides.update(table_guides(extra,add_cases))
    scripts=web_catalog(scripts)
    if not scripts:
        raise ValueError("指定的目录中没有可玩的案件文件。")
    return scripts,guides


def open_table(home=RUNTIME, *, gateway=None, cases=None, add_cases=None):
    scripts, guides=library(cases,add_cases)
    return Store(scripts,games=home/"games",gateway=gateway,allow_live=gateway is not None,
                 agent=NATIVE,guides=guides)


def main():
    parser=argparse.ArgumentParser(description="剧本杀 Agent v4 · 本机推理桌")
    parser.add_argument("--port",type=int,default=19641)
    parser.add_argument("--cases",type=Path,help="读取其他已核准的案件目录")
    parser.add_argument("--add-cases",type=Path,help="在当前目录之外追加另一套案件")
    parser.add_argument("--run",help="独立试玩目录名，限英文、数字、下划线及短横")
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--practice",action="store_true",help="离线演练，默认模式")
    mode.add_argument("--relay",action="store_true",help="由独立席位进程接收角色包并回交原稿")
    mode.add_argument("--models","--openlux",dest="models",action="store_true",help="开局选择 Claude、GPT 或 DeepSeek，按量计费")
    parser.add_argument("--ask-key",choices=("openlux","deepseek"),help="本次进程临时输入个人密钥，启动真实模式")
    parser.add_argument("--open",action="store_true",help="启动后自动打开浏览器")
    args=parser.parse_args()
    if not 0<=args.port<=65535:
        parser.error("请指定有效端口。")
    if args.run is not None and not re.fullmatch(r"[A-Za-z0-9_-]{1,60}",args.run):
        parser.error("请指定有效的试玩目录名。")
    if args.ask_key:
        import getpass,os
        if not sys.stdin.isatty():
            parser.error("请在交互式终端输入密钥。")
        key=getpass.getpass("只用于当前进程，输入不会显示。请输入个人 API Key > ").strip()
        if not key or not key.isascii() or not key.isprintable() or " " in key:
            parser.error("输入无效，未连接服务。")
        os.environ[args.ask_key.upper()+"_API_KEY"]=key
        del key
        args.models=True
    if args.models and not args.run:
        args.run="live"
    home=RUNTIME/"runs"/args.run if args.run else RUNTIME
    gateway=LocalRoles(home) if args.relay else None
    if args.models:
        from tabletop.models import ModelMenu
        gateway=ModelMenu(home)
    store=open_table(home,gateway=gateway,cases=args.cases,add_cases=args.add_cases)
    profile=digest([NATIVE,str(home),args.relay,store.cases,store.guides,store.strategy])
    if args.models:
        profile=digest([profile,"menu",store.strategy])
    try:
        app=LocalServer(args.port,store)
    except OSError:
        if args.open and same_launch(args.port,profile):
            url=f"http://127.0.0.1:{args.port}"
            print("游戏已在运行，继续访问",url)
            webbrowser.open(url)
            return 0
        print("端口不可用。请检查已有游戏窗口，或用 --port 选择空闲端口。")
        return 1
    with app:
        save_json(launch_file(app.server_port),dict(profile=profile,run=app.run_id))
        print("剧本杀 Agent v4 · 访问",app.origin,"｜", "可选模型" if args.models else "本机接席" if args.relay else "离线演练",
              "\n保留这个窗口。按 Ctrl+C 可结束服务，已完成的回合保存在本机。",flush=True)
        if args.open:
            threading.Timer(.4,lambda:webbrowser.open(app.origin)).start()
        try:
            app.serve_forever(.25)
        except KeyboardInterrupt:
            pass


if __name__=="__main__":
    sys.exit(main())
