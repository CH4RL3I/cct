"""Tests for the pure parts of cct (no tmux, no Claude needed). Run: python3 -m unittest"""
import importlib.machinery, importlib.util, os, tempfile, tomllib, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = tempfile.mkdtemp()
os.environ["CCT_CONFIG"] = os.path.join(TMP, "sessions.toml")
os.environ["XDG_STATE_HOME"] = os.path.join(TMP, "state")

_loader = importlib.machinery.SourceFileLoader("cct", str(ROOT / "cct"))
_spec = importlib.util.spec_from_loader("cct", _loader)
cct = importlib.util.module_from_spec(_spec)
_loader.exec_module(cct)

HOURS = 3600


def session(**kw):
    s = {"entrypoint": "cli", "status": "idle", "statusUpdatedAt": 1000}
    s.update(kw)
    return s


def tm(**kw):
    t = {"sleep": "1", "active": 0.0, "title": "Proj · A"}
    t.update(kw)
    return t


class Slug(unittest.TestCase):
    def test_ascii_and_dashes(self):
        self.assertEqual(cct.slug("Café menu rewrite"), "cafe-menu-rewrite")
        self.assertEqual(cct.slug("  Cockpit (CRM) 2 "), "cockpit-crm-2")

    def test_empty_falls_back(self):
        self.assertEqual(cct.slug("✨✨"), "session")

    def test_length_capped(self):
        self.assertLessEqual(len(cct.slug("x" * 100)), 24)

    def test_tmux_name_is_unique_per_session(self):
        a = cct.tname("work", "Fix login!", "aaaaaaaa-0000-0000-0000-000000000000")
        b = cct.tname("work", "Fix login?", "bbbbbbbb-0000-0000-0000-000000000000")
        self.assertEqual(a, "work-fix-login-aaaaaaaa")
        self.assertNotEqual(a, b)

    def test_tilde_only_replaces_whole_home(self):
        self.assertEqual(cct.tilde("/home/al/repo", "/home/al"), "~/repo")
        self.assertEqual(cct.tilde("/home/alice/repo", "/home/al"), "/home/alice/repo")
        self.assertEqual(cct.tilde("/backup/home/al/repo", "/home/al"), "/backup/home/al/repo")
        self.assertEqual(cct.tilde("/home/al", "/home/al"), "~")


class SleepVerdict(unittest.TestCase):
    NOW = 100 * HOURS

    def verdict(self, s=None, t="default", front="", shells=()):
        return cct.sleep_verdict(s or session(), self.NOW, 3, tm() if t == "default" else t, front, list(shells))

    def test_idle_long_enough_sleeps(self):
        ok, _ = self.verdict()
        self.assertTrue(ok)

    def test_busy_stays(self):
        self.assertFalse(self.verdict(session(status="busy"))[0])

    def test_recent_status_stays(self):
        s = session(statusUpdatedAt=(self.NOW - 1 * HOURS) * 1000)
        self.assertFalse(self.verdict(s)[0])

    def test_recent_tmux_activity_stays(self):
        self.assertFalse(self.verdict(t=tm(active=self.NOW - 60))[0])

    def test_not_in_tmux_stays(self):
        self.assertFalse(self.verdict(t=None)[0])

    def test_pane_without_loop_stays(self):
        self.assertFalse(self.verdict(t=tm(sleep=""))[0])

    def test_front_tab_stays(self):
        self.assertFalse(self.verdict(front="Proj · A")[0])

    def test_background_shell_stays(self):
        ok, why = self.verdict(shells=["/bin/zsh"])
        self.assertFalse(ok)
        self.assertIn("zsh", why)

    def test_missing_timestamp_stays(self):
        s = session()
        del s["statusUpdatedAt"]
        self.assertFalse(self.verdict(s)[0])

    def test_unknown_front_tab_stays(self):
        self.assertFalse(self.verdict(front=None)[0])

    def test_sdk_sessions_never_sleep(self):
        self.assertFalse(self.verdict(session(entrypoint="sdk-cli"))[0])


class ProcessIdentity(unittest.TestCase):
    def test_claude_commands(self):
        for c in ("claude --resume x", "/Users/a/.local/bin/claude", "node /x/@anthropic-ai/claude-code/cli.js"):
            self.assertTrue(cct.looks_like_claude(c), c)

    def test_other_commands_mentioning_claude(self):
        for c in ("vim /tmp/claude-notes", "python claude_helper.py", "less ~/.claude/x"):
            self.assertFalse(cct.looks_like_claude(c), c)

    def test_pid_reuse_is_rejected_by_start_time(self):
        me = os.getpid()
        self.assertFalse(cct.is_claude(me))  # python is not claude
        orig = cct.looks_like_claude
        cct.looks_like_claude = lambda c: True
        try:
            self.assertTrue(cct.is_claude(me))
            self.assertFalse(cct.is_claude(me, "Mon Jan  1 00:00:00 2001"))
        finally:
            cct.looks_like_claude = orig


class Classify(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.repo = os.path.join(self.home, "code", "shop")
        os.makedirs(self.repo)
        self.cfg = {
            "shop": {"dir": self.repo, "keywords": ["checkout"]},
            "blog": {"dir": self.home, "keywords": ["post", "draft", "seo"]},
            "misc": {"dir": self.home, "keywords": ["post"]},
        }

    def test_folder_wins(self):
        sub = os.path.join(self.repo, "api")
        os.makedirs(sub)
        self.assertEqual(cct.classify(self.cfg, sub, None, None, "", home=self.home), "shop")

    def test_sibling_folder_with_same_prefix_does_not_match(self):
        other = self.repo + "-old"
        os.makedirs(other)
        self.assertIsNone(cct.classify(self.cfg, other, None, None, "", home=self.home))

    def test_keywords_need_two_hits_and_a_lead(self):
        self.assertEqual(cct.classify(self.cfg, self.home, None, None, "new post draft", home=self.home), "blog")

    def test_single_keyword_is_unclear(self):
        self.assertIsNone(cct.classify(self.cfg, self.home, None, None, "the checkout page", home=self.home))

    def test_tie_is_unclear(self):
        cfg = {"a": {"dir": self.home, "keywords": ["x1", "x2"]}, "b": {"dir": self.home, "keywords": ["x1", "x2"]}}
        self.assertIsNone(cct.classify(cfg, self.home, None, None, "x1 x2", home=self.home))


class ConfigRoundTrip(unittest.TestCase):
    def test_save_keeps_header_settings_and_sessions(self):
        Path(cct.CONF).write_text(cct.EXAMPLE, encoding="utf-8")
        cfg = cct.load()
        cfg["example"]["sessions"].append(["Say \"hi\" · ä", "0123", "~/x"])
        cfg["example"]["splits"] = [["A", "B", "down"]]
        cct.save(cfg)
        text = Path(cct.CONF).read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# cct"))
        raw = tomllib.loads(text)
        self.assertEqual(raw["settings"]["claude"], "claude")
        self.assertEqual(raw["example"]["sessions"], [["Say \"hi\" · ä", "0123", "~/x"]])
        self.assertEqual(raw["example"]["splits"], [["A", "B", "down"]])

    def test_quoted_project_keys_survive(self):
        text = cct.render([], None, {"shop.web": {"title": "W", "sessions": []}})
        self.assertIn("shop.web", tomllib.loads(text))

    def test_bad_session_id_is_refused(self):
        Path(cct.CONF).write_text(cct.EXAMPLE.replace("sessions = [\n]", 'sessions = [["x", "abc; touch /tmp/pwned"]]'),
                                  encoding="utf-8")
        with self.assertRaises(SystemExit):
            cct.load()

    def test_bad_split_direction_is_refused(self):
        Path(cct.CONF).write_text(cct.EXAMPLE + 'splits = [["A", "B", "right end tell"]]\n', encoding="utf-8")
        with self.assertRaises(SystemExit):
            cct.load()

    def test_settings_defaults(self):
        s = cct.settings({})
        self.assertEqual(s["claude"], "claude")
        self.assertEqual(s["sleep_hours"], 3)


class Ghostty(unittest.TestCase):
    def test_splits_share_a_tab(self):
        d = {"title": "P", "dir": "/tmp", "sessions": [["A", "a1"], ["B", "b1"], ["C", "c1"]],
             "splits": [["A", "C", "down"]]}
        script, tabs = cct.ghostty_script("p", d, now=False, cmd_prefix="cct")
        self.assertEqual(tabs, 2)
        self.assertIn("direction down", script)
        self.assertIn("cct _tab c1 --wait", script)

    def test_chained_splits(self):
        d = {"sessions": [["C", "c"], ["B", "b"], ["A", "a"]], "splits": [["A", "B", "right"], ["B", "C", "down"]]}
        self.assertEqual(cct.layout(d), [("A", "a", None, None), ("B", "b", "A", "right"), ("C", "c", "B", "down")])

    def test_split_cycle_falls_back_to_tabs(self):
        d = {"sessions": [["A", "a"], ["B", "b"]], "splits": [["A", "B", "right"], ["B", "A", "right"]]}
        self.assertEqual({x[2] for x in cct.layout(d)}, {None})

    def test_tab_command_carries_config(self):
        script, _ = cct.ghostty_script("p", {"sessions": [["A", "a"]]}, now=True)
        self.assertIn("CCT_CONFIG=", script)

    def test_applescript_string_escaping(self):
        self.assertEqual(cct.as_str('a "b" \\c'), '"a \\"b\\" \\\\c"')


if __name__ == "__main__":
    unittest.main()
