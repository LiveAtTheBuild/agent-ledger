import json, os, subprocess, sys, tempfile, unittest, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, "watchers"))
        self.env = dict(os.environ, LEDGER_DIR=self.d)

    def tearDown(self):
        shutil.rmtree(self.d)

    def run_l(self, *a, ok=True):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "ledger.py"), *a],
                           capture_output=True, text=True, env=self.env)
        if ok:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def items(self):
        return json.load(open(os.path.join(self.d, "items.json")))["items"]

    def test_close_requires_evidence(self):
        self.run_l("add", "T1", "--title", "x")
        self.assertNotEqual(self.run_l("close", "T1", ok=False).returncode, 0)
        self.assertEqual(self.items()["T1"]["status"], "OPEN")
        self.run_l("close", "T1", "--evidence", "msg:1")
        self.assertEqual(self.items()["T1"]["status"], "DONE")

    def test_close_is_idempotent(self):
        self.run_l("add", "T1", "--title", "x")
        self.run_l("close", "T1", "--evidence", "msg:1")
        self.assertIn("no change", self.run_l("close", "T1", "--evidence", "msg:1").stdout)

    def test_reconcile_never_reopens(self):
        self.run_l("add", "B1", "--title", "bill", "--source", "feed:B1")
        self.run_l("close", "B1", "--evidence", "receipt:1")
        json.dump({"items": [{"id": "B1", "title": "bill", "source": "feed:B1", "status": "OPEN"}]},
                  open(os.path.join(self.d, "watchers", "feed.json"), "w"))
        out = self.run_l("reconcile").stdout
        self.assertIn("CONFLICT", out)
        self.assertEqual(self.items()["B1"]["status"], "DONE")

    def test_watcher_paid_only_reaches_unconfirmed(self):
        json.dump({"items": [{"id": "B2", "title": "bill", "status": "OPEN"}]},
                  open(os.path.join(self.d, "watchers", "feed.json"), "w"))
        self.run_l("reconcile")
        json.dump({"items": [{"id": "B2", "title": "bill", "status": "PAID_UNCONFIRMED",
                              "evidence": ["card statement"]}]},
                  open(os.path.join(self.d, "watchers", "feed.json"), "w"))
        self.run_l("reconcile")
        self.assertEqual(self.items()["B2"]["status"], "PAID_UNCONFIRMED")

    def test_every_write_is_logged(self):
        self.run_l("add", "T1", "--title", "x")
        self.run_l("update", "T1", "--notes", "hi")
        lines = open(os.path.join(self.d, "events.jsonl")).read().strip().split("\n")
        self.assertEqual([json.loads(l)["event"] for l in lines], ["add", "update"])

if __name__ == "__main__":
    unittest.main()
