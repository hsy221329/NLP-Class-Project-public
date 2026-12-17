"""Original examples for recoverable output and non-recoverable boundaries."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from audit.evidence import declaration
from audit.history import History
from audit.replay import replay
from play import open_table
from tabletop import releases
from tabletop.agent.turn import _spoken_line
from tabletop.common import ROOT, Invalid, compact
from tabletop.relay import LocalRoles
from tabletop.store import capability


class SpeechReview(TestCase):
    def table(self, *outputs, previous=False):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home=Path(folder.name)
        calls=[]
        def respond(messages):
            calls.append(messages)
            return outputs[len(calls)-1]
        desk=open_table(home,cases=ROOT/"examples",gateway=LocalRoles(home,respond,model="fixture"))
        with patch.object(releases,"HISTORY",releases.HISTORY[1:] if previous else releases.HISTORY):
            created=desk.create(dict(case="parcel",human="小禾",mode="live"))
        ticket,state=created["ticket"],created["state"]
        def act(kind,**fields):
            nonlocal state
            state=desk.mutate(ticket,dict(type=kind,rev=state["rev"],**fields))
            return state
        while state["phase"]!="talk":
            act(dict(warmup="open_book",reading="start")[state["phase"]])
        act("say",text="@林桥 封条还在吗？ @阿宁 两台机器校过吗？")
        return act,calls,home/"games"/capability(ticket)

    def test_two_names_and_receipts(self):
        plain="封条还在。是不是用的钟不一样？"
        act,calls,folder=self.table(plain,compact(dict(text="蓝色那台还不确定。",refs=["B1"])))
        act("step",seat="林桥")
        act("step",seat="阿宁")
        self.assertEqual(len(calls),2)
        history=History(folder)
        for key,shape in [("D2","plain"),("D3","object")]:
            turn=replay(history,key)
            self.assertEqual(turn.plan["speech_review"],dict(format=shape,disclosure="missing",status="needs_review"))
            self.assertFalse(declaration(turn)["structural_grant"])
            self.assertFalse(turn.plan["declaration"])
            self.assertIn("未声明披露方式",compact(turn.plan["observations"]))
        first=replay(history,"D2")
        self.assertEqual(first.decision.raw,plain)
        self.assertEqual(first.plan["content"],plain)
        self.assertFalse(first.plan["using"])
        self.assertNotIn("needs_review",compact(calls))

    def test_before_and_after(self):
        for previous in (True,False):
            act,calls,folder=self.table("封条还在。",compact(dict(text="封条完好。")),previous=previous)
            if previous:
                with self.assertRaises(Invalid):
                    act("step",seat="林桥")
                self.assertEqual(len(calls),2)
            else:
                act("step",seat="林桥")
                self.assertEqual(len(calls),1)

    def test_ambiguous_content(self):
        for text in ("", "bad", "【分析】我该怎么回答", "思考过程是这样", "林桥：封条还在。",
                     "<think>私记</think>我没动", '{"text":"封条', "先看。\n私记：去问。",
                     "我先说。 disclosure 据实", "分析如下", "私记在这里"):
            self.assertIsNone(_spoken_line(text))

    def test_explicit_permission_and_integrity_still_checked(self):
        good=compact(dict(text="挂钟四点。",disclosure="据实",refs=["B1"]))
        for bad in (compact(dict(text="封条还在",against="B1")),
                    compact(dict(text="封条还在",disclosure="L99",against="B1")),
                    "我有一张 B999 记录。", '{"text":"一句","text":"另一句"}', "林桥：封条还在。"):
            with self.subTest(bad=bad):
                act,calls,folder=self.table(bad,good)
                act("step",seat="林桥")
                self.assertEqual(len(calls),2)
                turn=replay(History(folder),"D2")
                self.assertTrue(turn.attempts[0].meta["reject"])
                self.assertNotIn("speech_review",turn.plan)
                self.assertEqual(turn.plan["declaration"],"据实")

    def test_incomplete_output_has_specific_notice(self):
        act,calls,_=self.table('{"text":"未完','{"text":')
        with self.assertRaisesRegex(Invalid,"分清完整台词"):
            act("step",seat="林桥")
        self.assertEqual(len(calls),2)
