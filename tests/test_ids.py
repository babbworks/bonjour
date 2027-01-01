import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))

from bonjour import ids, names  # noqa: E402

VECTORS = json.loads((pathlib.Path(__file__).parent / "vectors"
                      / "ids.json").read_text(encoding="utf-8"))


class Vectors(unittest.TestCase):
    """The same examples any other implementation must pass."""

    def test_canonical_id_and_code(self):
        for v in VECTORS:
            b = v["birth"]
            made = ids.birth(b["kind"], b["name"], b["device"], b["count"],
                             b["at"])
            self.assertEqual(ids.canonical(made).decode(), v["canonical"])
            self.assertEqual(ids.id_of(made), v["id"])
            self.assertEqual(ids.code_of(v["id"]), v["code"])


class Names(unittest.TestCase):
    def test_composed_and_decomposed_names_give_one_id(self):
        composed = ids.birth("person", "Zo\u00eb", "d-1", 1, 0)
        decomposed = ids.birth("person", "Zoe\u0308", "d-1", 1, 0)
        self.assertEqual(ids.id_of(composed), ids.id_of(decomposed))

    def test_outer_space_is_dropped(self):
        self.assertEqual(ids.birth("person", "  Ann ", "d-1", 1, 0)["name"],
                         "Ann")

    def test_control_characters_and_long_names_refused(self):
        for bad in ("Ann\nR", "a\x00", "x" * 201):
            with self.assertRaises(ids.IdError):
                ids.birth("person", bad, "d-1", 1, 0)

    def test_kind_is_a_plain_lowercase_word(self):
        self.assertEqual(ids.birth("Person", "", "d-1", 1, 0)["kind"],
                         "person")
        with self.assertRaises(ids.IdError):
            ids.birth("big client", "", "d-1", 1, 0)


class TypedBack(unittest.TestCase):
    def test_code_as_a_person_might_type_it(self):
        for typed in ("t0rxs-3r3va", "T0RXS3R3VA", " torxs 3r3va "):
            self.assertEqual(ids.parse_code(typed), "T0RXS-3R3VA")

    def test_not_a_code(self):
        for typed in ("K7-0001", "Ann", "T0RXS-3R3VAA", "T0RXS-3R3VU"):
            self.assertIsNone(ids.parse_code(typed))


class Device(unittest.TestCase):
    def test_tag_and_number_fit_the_name_grammar(self):
        for _ in range(200):
            device = ids.new_device()
            number = ids.number(device["tag"], 42)
            self.assertEqual(len(number), 7)
            self.assertEqual(names.fold_name(number), number.lower())
            self.assertEqual(device["count"], 0)


if __name__ == "__main__":
    unittest.main()
