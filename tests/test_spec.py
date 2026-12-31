import unittest
from pathlib import Path

from archcoder import spec
from archcoder.spec import contracts, markdown, plantuml

EXAMPLE = Path(__file__).parent.parent / "examples" / "space-fractions"


class MarkdownTest(unittest.TestCase):
    def test_hash_inside_a_code_block_is_not_a_heading(self):
        sections = markdown.parse("# A\n```yml\n# comment\nkey: 1\n```\n## B\ntext")
        self.assertEqual([s.title for s in sections], ["A", "B"])
        self.assertEqual(sections[0].code[0].text, "# comment\nkey: 1")
        self.assertEqual(sections[1].path, ["A"])

    def test_table_with_escaped_pipe_and_short_row(self):
        table = markdown.parse("# T\n| a | b |\n| --- | --- |\n| x \\| y | 2 |\n| z |")[0].tables[0]
        self.assertEqual(table, [{"a": "x | y", "b": "2"}, {"a": "z", "b": ""}])

    def test_windows_line_ends_and_unclosed_fence(self):
        sections = markdown.parse("# A\r\n```sql\r\nSELECT 1;")
        self.assertEqual(sections[0].code[0].text, "SELECT 1;")


class PlantUmlTest(unittest.TestCase):
    def test_class_members_keep_generic_types(self):
        d = plantuml.parse_diagram("@startuml ClassDiagram\nclass A {\n - m: Map<string, int>\n + f(a: Map<string,int>, b: int): List<A>\n}\nA \"1\" *-- \"many\" B : owns\n@enduml")
        method = d["classes"][0]["methods"][0]
        self.assertEqual([p["type"] for p in method["params"]], ["Map<string,int>", "int"])
        self.assertEqual(d["classes"][0]["attributes"][0]["type"], "Map<string, int>")
        self.assertEqual(d["relations"], [{"from": "A", "to": "B", "arrow": "*--", "label": "owns"}])

    def test_both_alias_orders(self):
        d = plantuml.parse_diagram('@startuml UseCase\nactor U as "End User"\nusecase "Play" as (P)\nU -- (P)\n@enduml')
        self.assertEqual([(e["id"], e["label"]) for e in d["elements"]], [("U", "End User"), ("P", "Play")])

    def test_unknown_lines_are_reported(self):
        self.assertIn("unparsed", plantuml.parse_diagram("@startuml State\nstate A\n%% what\n@enduml"))


class DesignTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.design = spec.load(EXAMPLE / "Architecture_Documentation.md", EXAMPLE / "Architecture_View.md")

    def test_every_diagram_is_read_completely(self):
        kinds = [d["kind"] for d in self.design["diagrams"]]
        self.assertEqual(kinds, ["usecase", "class", "object", "state", "activity", "sequence", "sequence", "collaboration",
                                 "collaboration", "package", "component", "deployment", "container"])
        self.assertEqual([d["name"] for d in self.design["diagrams"] if d.get("unparsed")], [])

    def test_contracts_requirements_and_deliverables(self):
        self.assertEqual({c["kind"] for c in self.design["contracts"]}, {"openapi", "proto", "sql", "kubernetes", "csv"})
        self.assertEqual([r["id"] for r in self.design["requirements"]], ["ASR-1", "ASR-2", "FR-1", "NFR-1"])
        self.assertIn("sql/game_ddl.sql", self.design["deliverables"])
        self.assertEqual(self.design["system"]["slug"], "space-fractions")

    def test_known_contradictions_are_found(self):
        rules = [f["rule"] for f in self.design["findings"]]
        for rule in ("type-conflict", "missing-artifact", "undocumented-component", "use-case-without-api", "slo-mismatch", "platform-conflict"):
            self.assertIn(rule, rules)

    def test_a_consistent_design_has_no_findings(self):
        doc = ("# Overview\nThe Shop system sells.\n- CartComponent: responsible for carts\n## CartComponent\n"
               "```yml\nopenapi: 3.0.0\npaths:\n  /cart:\n    get:\n      summary: Show cart\n```\n")
        view = ("## LogicView\n```plantuml\n@startuml ClassDiagram\nclass Cart {\n + show(): void\n}\n@enduml\n```\n"
                "```plantuml\n@startuml UseCase\nusecase \"Show Cart\" as (S)\n@enduml\n```\n"
                "```plantuml\n@startuml ComponentDiagram\ncomponent CartComponent\n@enduml\n```\n")
        self.assertEqual(spec.build(doc, view)["findings"], [])

    def test_swapped_files_give_a_clear_message(self):
        with self.assertRaisesRegex(spec.DesignError, "swapped"):
            spec.load(EXAMPLE / "Architecture_View.md", EXAMPLE / "Architecture_Documentation.md")

    def test_missing_and_binary_files(self):
        with self.assertRaisesRegex(spec.DesignError, "not found"):
            spec.load("nope.md", EXAMPLE / "Architecture_View.md")

    def test_invalid_yaml_does_not_stop_the_reader(self):
        self.assertEqual(contracts.read_block("yml", "a: [1")["kind"], "invalid")


if __name__ == "__main__":
    unittest.main()
