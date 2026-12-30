import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))

from bonjour import ids, register  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name) / "state"
        self.reg = register.Register(self.root)


class Making(Base):
    def test_named_and_unnamed(self):
        a = self.reg.new("person", "Ann R", now=100)
        b = self.reg.new("customer", now=101)
        self.assertEqual(a["name"], "Ann R")
        self.assertEqual(b["name"], "")
        self.assertTrue(a["number"].endswith("-0001"))
        self.assertTrue(b["number"].endswith("-0002"))
        self.assertEqual(a["code"], ids.code_of(a["id"]))

    def test_same_name_twice_makes_two_things(self):
        a = self.reg.new("person", "Ann R", now=100)
        b = self.reg.new("person", "Ann R", now=100)
        self.assertNotEqual(a["id"], b["id"])

    def test_count_survives_reopening(self):
        self.reg.new("person", now=1)
        again = register.Register(self.root)
        self.assertTrue(again.new("person", now=2)["number"].endswith("-0002"))

    def test_two_open_registers_never_issue_one_number(self):
        other = register.Register(self.root)
        numbers = [r.new("person", now=1)["number"]
                   for r in (self.reg, other, self.reg, other)]
        self.assertEqual(len(set(numbers)), 4)

    def test_lost_device_file_means_a_new_device(self):
        a = self.reg.new("person", now=1)
        (self.root / "device.json").unlink()
        b = self.reg.new("person", now=1)
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(len(self.reg.all()), 2)

    def test_damaged_device_file_is_not_silently_replaced(self):
        self.reg.new("person", now=1)
        (self.root / "device.json").write_text("{")
        with self.assertRaises(register.RegisterError):
            self.reg.new("person", now=2)


class Finding(Base):
    def test_by_number_code_id_and_name(self):
        a = self.reg.new("person", "Ann R", now=1)
        for ref in (a["number"].lower(), a["code"].replace("-", ""), a["id"],
                    "ann r"):
            self.assertEqual([e["id"] for e in self.reg.find(ref)], [a["id"]],
                             ref)

    def test_shows_every_match(self):
        self.reg.new("person", "Ann R", now=1)
        self.reg.new("customer", "Ann R", now=2)
        self.assertEqual(len(self.reg.find("Ann R")), 2)
        self.assertEqual(self.reg.find("nobody"), [])
        self.assertEqual(self.reg.find(""), [])


class Naming(Base):
    def test_rename_adds_and_keeps_the_id(self):
        a = self.reg.new("person", now=1)
        before = (self.root / "register.jsonl").read_text()
        renamed = self.reg.name(a["number"], "Ann R", now=2)
        self.assertEqual(renamed["id"], a["id"])
        self.assertEqual(renamed["code"], a["code"])
        self.assertEqual(self.reg.find("Ann R")[0]["id"], a["id"])
        self.assertTrue((self.root / "register.jsonl").read_text()
                        .startswith(before))

    def test_needs_exactly_one_match_and_a_name(self):
        self.reg.new("person", "Ann", now=1)
        self.reg.new("person", "Ann", now=2)
        for ref, name in (("Ann", "Bo"), ("nobody", "Bo")):
            with self.assertRaises(register.RegisterError):
                self.reg.name(ref, name, now=3)
        number = self.reg.all()[0]["number"]
        with self.assertRaises(register.RegisterError):
            self.reg.name(number, "  ", now=3)


class Same(Base):
    def setUp(self):
        super().setUp()
        self.a = self.reg.new("person", "Ann", now=1)
        self.b = self.reg.new("person", "Ann R", now=2)

    def test_any_reference_leads_to_the_one_kept(self):
        kept = self.reg.same(self.a["number"], self.b["number"], now=3)
        self.assertEqual(kept["id"], self.a["id"])
        self.assertEqual(kept["also"], [self.b["code"]])
        for ref in (self.b["number"], self.b["code"], self.b["id"], "Ann R",
                    "Ann"):
            self.assertEqual([t["id"] for t in self.reg.find(ref)],
                             [self.a["id"]], ref)
        self.assertEqual(len(self.reg.all()), 1)

    def test_a_chain_resolves_to_the_end(self):
        c = self.reg.new("person", now=3)
        self.reg.same(self.a["number"], self.b["number"], now=4)
        self.reg.same(c["number"], self.a["number"], now=5)
        self.assertEqual(self.reg.find(self.b["code"])[0]["id"], c["id"])
        self.assertEqual(sorted(self.reg.find(c["number"])[0]["also"]),
                         sorted([self.a["code"], self.b["code"]]))

    def test_refused_when_already_one_or_different_kinds(self):
        shop = self.reg.new("customer", now=3)
        with self.assertRaises(register.RegisterError):
            self.reg.same(self.a["number"], shop["number"], now=4)
        self.reg.same(self.a["number"], self.b["number"], now=4)
        for pair in ((self.a, self.b), (self.b, self.a), (self.a, self.a)):
            with self.assertRaises(register.RegisterError):
                self.reg.same(pair[0]["number"], pair[1]["number"], now=5)


class TornWrite(Base):
    def test_half_written_last_line_is_dropped(self):
        a = self.reg.new("person", now=1)
        path = self.root / "register.jsonl"
        with path.open("a") as f:
            f.write('{"t":"bir')
        self.assertEqual(len(self.reg.all()), 1)
        b = self.reg.new("person", now=2)
        self.assertEqual([e["id"] for e in self.reg.all()],
                         [a["id"], b["id"]])

    def test_damage_elsewhere_is_reported(self):
        self.reg.new("person", now=1)
        path = self.root / "register.jsonl"
        path.write_text("not json\n" + path.read_text())
        with self.assertRaises(register.RegisterError):
            self.reg.all()


class Sending(Base):
    def test_unsent_until_marked_per_board(self):
        a = self.reg.new("person", now=1)
        self.reg.name(a["number"], "Ann", now=2)
        todo = self.reg.unsent("demo")
        self.assertEqual([e["t"] for e in todo], ["birth", "name"])
        self.reg.mark_sent(todo[0]["key"], "demo", "sha256:aa")
        self.assertEqual([e["t"] for e in self.reg.unsent("demo")], ["name"])
        self.assertEqual(self.reg.act_of(a["id"], "demo"), "sha256:aa")
        self.assertEqual(len(self.reg.unsent("other")), 2)


if __name__ == "__main__":
    unittest.main()
