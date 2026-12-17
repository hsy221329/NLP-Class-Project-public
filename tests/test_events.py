from unittest import TestCase

from tabletop.agent.events import clocks, cues, days, mentions, rank, slices

ROLES = ["小马", "小林", "小刘", "小王"]


def message(actor, text, key="D1", peer=""):
    return dict(id=key, stage=1, actor=actor, peer=peer, text=text)


class MentionTests(TestCase):
    def test_offsets_include_quoted_punctuation(self):
        text = '早晨他问“还好吗？要不要回去？”，她说「先不用」。\n “后面没引号\n   我先回去。 '
        pieces = [text[a:b] for a, b in slices(text)]
        self.assertEqual("".join(pieces), text)
        self.assertEqual(pieces[0], '早晨他问“还好吗？要不要回去？”，她说「先不用」。')
        self.assertNotIn("提问", cues(pieces[0]))
        self.assertIn("提问", cues("上午谁看见他了吗？"))
        self.assertNotIn("否定", cues("小马说“我没拿过”。"))
        self.assertIn("推测", cues("我猜是小马。"))
        for m in mentions([message("小马", text)], ROLES):
            self.assertEqual(text[m.start:m.end], m.words)

    def test_period_range_and_date(self):
        checks = {"昨晚十一点到凌晨两点": "23:00–02:00", "下午三点一刻": "15:15",
                  "9:15": "09:15", "九点一刻": "09:15", "上午九时十五分": "09:15",
                  "下午2点至3点半": "14:00–15:30", "中午十二点左右": "12:00左右",
                  "晚上十点前": "22:00前"}
        for text, expected in checks.items():
            with self.subTest(text):
                self.assertEqual([c.label for c in clocks(text)], [expected])
        self.assertFalse(clocks("一点都没有，一点也不。"))
        self.assertEqual(days("四月七日"), ((4, 7),))
        self.assertEqual(days("8 月 25 日"), ((8, 25),))
        self.assertEqual(days("8 月 25 日后\n9 月 1 日"), ((8, 25), (9, 1)))
        self.assertFalse(days("2025号楼，1234日，15月6日"))
        self.assertEqual(days("17号柜"), ())

    def test_heading_does_not_escape_page(self):
        items = [dict(id="B1", owner="小刘", kind="memory", text="8月7日\n>> 9:00\n你去了前台。"),
                 dict(id="B2", owner="小刘", kind="memory", text="后来你走了。")]
        a, b, c, d = mentions(items, ROLES)
        self.assertEqual(c.times[0].label, "09:00")
        self.assertEqual(c.dates, ((8, 7),))
        self.assertEqual(c.recipients, ("小刘",))
        self.assertFalse(d.dates or d.times)

    def test_distinct_occurrences_same_wording(self):
        same = "我见过小王。"
        rows = [message("小刘", same), message("小林", same, key="W1", peer="小王"),
                message("小马", "我没见过小王。", key="D2")]
        a, b, c = mentions(rows, ROLES)
        self.assertNotEqual(a.speaker, b.speaker)
        self.assertEqual(b.recipients, ("小林", "小王"))
        self.assertEqual(a.recipients, tuple(ROLES))
        self.assertIn("否定", c.mode)

    def test_near_duplicate_different_afternoon(self):
        rows = [message("小林", "上午三点一刻小林交给小马一封信。"),
                message("小王", "15:15 我把信递给了小马。", "D2"),
                message("小刘", "我才没收到信。", "D3")]
        links = rank(rows, "小马说下午三点一刻签收的那封信，谁交给他的？", ROLES)
        self.assertEqual(links[0].source, "D2")
        self.assertIn("同时刻", links[0].signals)
        self.assertIn("动作", links[0].signals)

    def test_echo_question_does_not_beat_witness_inside_interval(self):
        rows = [message("小林", "我在9:20到9:40都在楼下，只遇见过小马。"),
                message("小王", "小林从八点半开始就在收拾东西。", "D2"),
                message("小刘", "我要问的是小林九点半见过谁？", "D3")]
        links = rank(rows, "小林在九点半到底见过谁？", ROLES)
        self.assertEqual(links[0].source, "D1")
        self.assertIn("时段相交", links[0].signals)
        self.assertEqual(links[0].mention.speaker, "小林")

    def test_only_relevant_clause_has_link(self):
        msg = message("小马", "老王还没来。我下午三点到了办公室。上周我已经来过。")
        link, = rank([msg], "谁15:00在办公室？", ROLES)
        self.assertEqual(link.mention.words, "我下午三点到了办公室。")
        self.assertFalse(rank([msg], "  ", ROLES))
        self.assertFalse(rank([dict(id="B1", kind="rule", text="来过办公室")], "办公室", ROLES))
