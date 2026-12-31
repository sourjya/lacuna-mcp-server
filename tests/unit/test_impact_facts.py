"""Tests for AST fact extraction (LCN-19, phase 1).

Spec: docs/research/impact-rating-learning-loop-spec.md, section 4.3, the
fact table. Each fact kind is read from a small source string and must come
back with the line it was found on. No test touches the network or disk
beyond a temporary folder.
"""

from pathlib import Path

from lacuna_mcp_server.impact.facts import Fact, extract_facts, file_facts


def _kinds(facts: list[Fact], kind: str) -> list[tuple[str, int]]:
    """The (name, line) pairs of one fact kind, in the order found."""
    return [(f.name, f.line) for f in facts if f.kind == kind]


class TestImports:
    def test_plain_import_gives_dotted_name(self) -> None:
        facts = extract_facts("import a.b\n", "m.py")
        assert _kinds(facts, "imports") == [("a.b", 1)]

    def test_from_import_gives_module_and_member(self) -> None:
        facts = extract_facts("x = 1\nfrom a.b import c\n", "m.py")
        assert _kinds(facts, "imports") == [("a.b", 2), ("a.b.c", 2)]

    def test_relative_import_becomes_full_module_path(self) -> None:
        facts = extract_facts("from . import x\nfrom ..y import z\n", "pkg/sub/mod.py")
        assert _kinds(facts, "imports") == [
            ("pkg.sub", 1),
            ("pkg.sub.x", 1),
            ("pkg.y", 2),
            ("pkg.y.z", 2),
        ]

    def test_relative_import_in_init_is_relative_to_its_own_package(self) -> None:
        facts = extract_facts("from .core import k\n", "pkg/__init__.py")
        assert _kinds(facts, "imports") == [("pkg.core", 1), ("pkg.core.k", 1)]


class TestNames:
    def test_calls_record_the_last_name(self) -> None:
        facts = extract_facts("x.y.save()\nrun()\n", "m.py")
        assert _kinds(facts, "calls") == [("save", 1), ("run", 2)]

    def test_assigns_record_the_last_name_of_each_target(self) -> None:
        facts = extract_facts("A = 1\nself.b = 2\nc, d = 3, 4\ne: int = 5\n", "m.py")
        assert _kinds(facts, "assigns") == [("A", 1), ("b", 2), ("c", 3), ("d", 3), ("e", 4)]

    def test_functions_at_any_depth(self) -> None:
        src = "def a():\n    def b():\n        pass\nclass K:\n    async def c(self):\n        pass\n"
        assert _kinds(extract_facts(src, "m.py"), "defines_function") == [("a", 1), ("b", 2), ("c", 5)]

    def test_classes_and_bases(self) -> None:
        facts = extract_facts("class K(mod.BaseView, Mixin):\n    pass\n", "m.py")
        assert _kinds(facts, "defines_class") == [("K", 1)]
        assert _kinds(facts, "inherits") == [("BaseView", 1), ("Mixin", 1)]

    def test_decorators_record_the_last_name(self) -> None:
        src = "@app.get('/')\ndef f():\n    pass\n\n@task\ndef g():\n    pass\n"
        assert _kinds(extract_facts(src, "m.py"), "decorated_with") == [("get", 1), ("task", 5)]


class TestStoredFields:
    def test_field_in_class_body_is_stored(self) -> None:
        src = "class U:\n    password = models.CharField()\n    other = compute()\n"
        facts = extract_facts(src, "m.py")
        assert _kinds(facts, "stores_field") == [("password", 2)]
        assert _kinds(facts, "stores_decimal_field") == []

    def test_each_field_suffix_counts(self) -> None:
        src = (
            "class U:\n"
            "    a = ForeignKey()\n"
            "    b = Column()\n"
            "    c = mapped_column()\n"
            "    d = relationship()\n"
            "    e: Mapped[int] = mapped_column()\n"
        )
        names = [n for n, _ in _kinds(extract_facts(src, "m.py"), "stores_field")]
        assert names == ["a", "b", "c", "d", "e"]

    def test_decimal_field_is_also_a_decimal_field(self) -> None:
        src = "class O:\n    total = models.DecimalField()\n    fee = MoneyField()\n"
        facts = extract_facts(src, "m.py")
        assert _kinds(facts, "stores_field") == [("total", 2), ("fee", 3)]
        assert _kinds(facts, "stores_decimal_field") == [("total", 2), ("fee", 3)]

    def test_field_outside_a_class_body_is_not_stored(self) -> None:
        facts = extract_facts("password = CharField()\n", "m.py")
        assert _kinds(facts, "stores_field") == []


class TestPathParts:
    def test_each_directory_is_a_path_part(self) -> None:
        facts = extract_facts("x = 1\n", "app/scripts/run.py")
        assert sorted(n for n, _ in _kinds(facts, "path_part")) == ["app", "scripts"]

    def test_root_file_has_no_path_part(self) -> None:
        assert _kinds(extract_facts("x = 1\n", "run.py"), "path_part") == []


class TestFileFacts:
    def test_unparseable_file_gives_none(self, tmp_path: Path) -> None:
        (tmp_path / "bad.py").write_text("def (:\n")
        assert file_facts(tmp_path, "bad.py") is None

    def test_reads_file_from_root(self, tmp_path: Path) -> None:
        (tmp_path / "ok.py").write_text("import stripe\n")
        facts = file_facts(tmp_path, "ok.py")
        assert facts is not None
        assert _kinds(facts, "imports") == [("stripe", 1)]

    def test_same_source_gives_same_facts(self) -> None:
        src = "import a\nclass K(B):\n    x = Field()\n"
        assert extract_facts(src, "p/m.py") == extract_facts(src, "p/m.py")
