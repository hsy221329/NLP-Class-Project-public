"""Clean-checkout, offline checks. Scripted model responses, no network calls."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from audit.__main__ import verify
from audit.history import History
from play import open_table
from study import course, trials
from tabletop.agent import exhibits
from tabletop.common import Invalid, ROOT, compact, read_json
from tabletop.relay import LocalRoles
from tabletop.return_data import export_bundle
from tabletop.store import capability


class Course(TestCase):
    def test_document_requests(self):
        for pos,neg,minimum in ((course.WHOLE,course.OTHER,9),(course.MORE_WHOLE,course.MORE_OTHER,11)):
            new=course.attachment(pos,neg,exhibits.READING_VERSION)
            self.assertFalse(new["fp"])
            self.assertGreaterEqual(new["tp"],minimum)
        self.assertTrue(exhibits.whole_request("你把整页贴出来"))
        for q in ("你想看看原文吗？","你看一下原文","你看看这页","请你看看原文","给我","给我看看"):
            self.assertFalse(exhibits.whole_request(q),q)

    def test_classroom_closure_and_feedback(self):
        with TemporaryDirectory() as tmp:
            home=Path(tmp)
            seen=[]
            def respond(messages):
                p=json.loads(messages[-1]["content"])
                seen.append(p)
                if "options" in p:
                    return compact(dict(choice=p["options"][1],reason="两次读数相差十五分钟。",sources=["B1"]))
                return compact(dict(text="封条还在，我想先核对时间。",refs=["B1"],disclosure="据实"))
            desk=open_table(home,cases=ROOT/"examples",gateway=LocalRoles(home,respond,model="fixture"))
            desk.classroom_id="fixture"
            info=desk.info()
            self.assertTrue(info["group_edition"] and info["review_available"])
            self.assertEqual([x["id"] for x in info["cases"]],["parcel","beacon"])
            start=desk.create(dict(case="parcel",human="小禾",mode="live"))
            ticket,state=start["ticket"],start["state"]
            def act(kind,**fields):
                nonlocal state
                state=desk.mutate(ticket,dict(type=kind,rev=state["rev"],**fields))
            while state["phase"]!="talk":
                act(dict(warmup="open_book",reading="start")[state["phase"]])
            act("say",text="锁箱时挂钟几点？",target="林桥")
            act("step",seat="林桥")
            self.assertNotIn("校准单送到了",compact(seen))
            review=dict(turn="D2",live=False)
            self.assertRaises(Invalid,desk.review,ticket,review)
            flag=dict(key="",categories=["有帮助"],note="评分记录测试",opened_rev=state["rev"])
            for bad in ("实名","P00","01"):
                self.assertRaises(Invalid,desk.report,ticket,dict(flag,rating=dict(code=bad,initiative=4,natural=3,burden=1)))
            score=dict(code="P01",initiative=4,natural=3,burden=1)
            self.assertRaises(Invalid,desk.report,ticket,dict(flag,rating=dict(score,natural=True)))
            self.assertRaises(Invalid,desk.report,ticket,dict(flag,key="D2",rating=score))
            desk.report(ticket,dict(flag,rating=score))
            act("next")
            act("solve",choice=state["options"][1],reason="独立投票测试标志")
            act("count")
            act("count")
            self.assertEqual(state["phase"],"closed")
            self.assertEqual(len(seen),3)
            for forbidden in ("P01","独立投票测试标志","评分记录测试"):
                self.assertNotIn(forbidden,compact(seen))
            self.assertIn("校准单送到了",compact(seen[-2:]))
            self.assertEqual([x["key"] for x in state["result"]["review_turns"]],["D2"])
            self.assertRaises(Invalid,desk.review,ticket,dict(review,turn="D1"))
            self.assertIn("封条还在",desk.review(ticket,review)["html"])
            h=History(home/"games"/capability(ticket))
            self.assertEqual(verify(h)["ballots"],2)
            case=read_json(export_bundle(home,home/"returns")/"index.json")
            self.assertEqual(case["games"][0]["feedback"][0]["rating"],score)
            self.assertEqual(trials.collect([case]),{})  # A fixture cannot count as a tester.
            desk.group={"service_id":"old"}
            self.assertFalse(desk.info()["review_available"])
            self.assertRaises(Invalid,desk.review,ticket,review)

    def test_repeated_participants_and_exports(self):
        def game(code,i,value):
            note=dict(id="n",time=1,game_id=i,rev=3,rating=dict(code=code,initiative=value,natural=4,burden=2))
            return dict(case="sample",model="test",mode="live",transport="openlux",game_release="test",
                        game_id=i,rev=5,feedback=[note])
        index={"games":[game("P01",1,1),game("P01",2,3),game("P02",3,5)]}
        revised=deepcopy(index)
        row=revised["games"][0]["feedback"][0]
        row.update(time=2,id="later")
        row["rating"]["initiative"]=3
        data=trials.collect([revised,index,index])
        (_,stats),=trials.summarize(data)
        self.assertEqual((stats["games"],stats["codes"],stats["median"]["initiative"]),(3,2,4))
        row["rating"]["code"]="P03"
        self.assertRaises(ValueError,trials.collect,[index,revised])
