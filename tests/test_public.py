"""Exercise the export through the real engine. Provider transports are offline doubles."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import os

from audit.__main__ import verify
from audit.history import History
from audit.replay import replay
from play import open_table
from tabletop import models, openlux, provider
from tabletop.common import compact
from tabletop.relay import LocalRoles
from tabletop.return_data import export_bundle
from tabletop.store import capability


class PublicGame(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.home=self.root/"run"
        for m in (patch.object(openlux,"ROUND",self.root/"openlux"),
                  patch.object(models,"LIBRARY",self.root),patch.dict(os.environ,{},clear=True)):
            m.start()
            self.addCleanup(m.stop)

    def start(self, gateway, **opts):
        store=open_table(self.home,gateway=gateway)
        data=store.create(dict(case="beacon",human="小满",mode="live",**opts))
        ticket,state=data["ticket"],data["state"]
        def act(kind,**kw):
            nonlocal state
            state=store.mutate(ticket,dict(type=kind,rev=state["rev"],**kw))
            return state
        while state["phase"]!="talk":
            act(dict(warmup="open_book",reading="start")[state["phase"]])
        self.folder=self.home/"games"/capability(ticket)
        return act

    def test_no_implicit_key(self):
        menu=models.ModelMenu(self.home)
        self.assertTrue(menu.options())
        self.assertTrue(all(x["notice"] for x in menu.options()))
        self.assertFalse(open_table(self.home,gateway=menu).info()["live"])

    def check_line(self, model):
        key="local-sentinel-only-for-offline-tests"
        os.environ[models.route(model).upper()+"_API_KEY"]=key
        act=self.start(models.ModelMenu(self.home),model=model)
        act("say",text="你单听的那一路里有鸭叫吗？",target="周末")
        act("step",seat="周末")
        h=History(self.folder)
        self.assertEqual(verify(h)["calls"],1)
        line=replay(h,"D2")
        self.assertEqual(line.plan["speech_review"]["status"],"needs_review")
        self.assertNotIn("自动化日志记录了",compact(line.decision.packet))
        export_bundle(self.home,self.root/"feedback")
        for f in self.root.rglob("*"):
            if f.is_file():
                self.assertNotIn(key.encode(),f.read_bytes(),str(f))

    def test_gpt_plain(self):
        response=dict(model="gpt-6.1-sol",status="completed",usage=dict(input_tokens=5,output_tokens=2),
                      output=[dict(type="message",content=[dict(type="output_text",text="我听的只有合唱。")])])
        with patch.object(openlux,"exchange",return_value=response):
            self.check_line(response["model"])

    def test_claude_missing_declaration(self):
        response=dict(model=openlux.MODEL,stop_reason="end_turn",usage=dict(input_tokens=5,output_tokens=2),
                      content=[dict(type="text",text=compact(dict(text="我听的只有合唱。")))])
        with patch.object(openlux,"exchange",return_value=response):
            self.check_line(response["model"])

    def test_deepseek_missing_declaration(self):
        response=dict(model=provider.MODEL,usage=dict(prompt_tokens=5,completion_tokens=2),
                      choices=[dict(finish_reason="stop",message=dict(content=compact(dict(text="我听的只有合唱。"))))])
        with patch.object(provider,"_chat",return_value=response):
            self.check_line(response["model"])

    def test_explicit_lock_still_vetoes_plain_text(self):
        out=iter(["我捏了鸭子。","我只知道后台有道具。"])
        act=self.start(LocalRoles(self.home,lambda msgs:next(out),model="fixture"))
        act("say",text="你干了什么？",target="唐圆")
        act("step",seat="唐圆")
        t=replay(History(self.folder),"D2")
        self.assertIn("保密项",t.attempts[0].meta["reject"])
        self.assertEqual(t.plan["content"],"我只知道后台有道具。")

    def test_private_channel_never_receives_public_license(self):
        act=self.start(LocalRoles(self.home,lambda msgs:"我只看了表。",model="fixture"))
        act("say",text="你碰到台子了吗？",peer="罗盘")
        act("step",seat="罗盘",peer="罗盘")
        h=History(self.folder)
        t=replay(h,list(h.keys)[-1])
        self.assertFalse(t.decision.packet["allowed"])
        self.assertFalse(t.plan["license"])

    def test_all_public_seats_can_start_and_see_only_their_book(self):
        desk=open_table(self.home)
        for case in desk.cases.values():
            for seat in case["roles"]:
                result=desk.create(dict(case=case["id"],human=seat,mode="practice"))
                state=result["state"]
                while state["phase"]!="talk":
                    state=desk.mutate(result["ticket"],dict(type=dict(warmup="open_book",reading="start")[state["phase"]],rev=state["rev"]))
                visible=compact(state)
                self.assertNotIn(case["answer"]["text"],visible)
                for owner,role in case["roles"].items():
                    for page in role["book"]:
                        if owner!=seat or page["stage"]>1:
                            self.assertNotIn(page["text"],visible)

    def test_formal_grant_requires_the_private_source(self):
        outputs=iter([compact(dict(text="我没碰过。",disclosure="L1",against="B9")),
                      compact(dict(text="我没碰过。",disclosure="L1",against="B1"))])
        act=self.start(LocalRoles(self.home,lambda msgs:next(outputs),model="fixture"))
        act("say",text="你碰过推子吗？",target="罗盘")
        act("step",seat="罗盘")
        t=replay(History(self.folder),"D2")
        self.assertIn("against",t.attempts[0].meta["reject"])
        self.assertEqual(t.plan["license"],"L1")
        self.assertEqual(t.plan["against"],"B1")
