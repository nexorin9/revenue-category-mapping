"""任务 4 回归：version_id 可复算、节点规则往返、路径反查。"""

from revenue_category.dictionary.model import CategoryNode, DictionaryVersion, NodeRule


def _tree():
    return (
        CategoryNode(
            code="BED",
            name="床位",
            aliases=("床位费", "普通床位费"),
            effective_from="2021-09-06",
            rule=NodeRule(
                applies_to=("住院床位",),
                excludes=("陪护床",),
                requires_dept=("0101",),
                tie_break="code_first",
                basis_ref="医保办发〔2021〕34 号 §1",
            ),
        ),
        CategoryNode(
            code="BED-SUB",
            name="普通病房床位",
            parent_code="BED",
            effective_from="2021-09-06",
        ),
        CategoryNode(code="DIAG", name="诊察", aliases=("诊察费", "查房费")),
    )


def test_version_id两次一致可复算():
    a = DictionaryVersion(nodes=_tree(), region="320100", batch="2021", effective_period="2026-10")
    b = DictionaryVersion(nodes=_tree(), region="320100", batch="2021", effective_period="2026-10")
    assert a.version_id == b.version_id
    assert a.version_id == a.compute_version()
    assert len(a.version_id) == 16


def test_版本元数据变化则版本号变化():
    a = DictionaryVersion(nodes=_tree(), region="320100")
    b = DictionaryVersion(nodes=_tree(), region="320200")
    assert a.version_id != b.version_id


def test_节点附带规则序列化往返():
    node = _tree()[0]
    restored = CategoryNode(**node.as_dict())
    assert restored == node
    assert restored.rule.excludes == ("陪护床",)


def test_路径反查():
    version = DictionaryVersion(nodes=_tree())
    assert version.path_of("BED-SUB") == ("BED", "BED-SUB")
    assert version.path_of("DIAG") == ("DIAG",)
    assert version.path_of("NOT-EXIST") == ()


def test_by_code索引():
    version = DictionaryVersion(nodes=_tree())
    assert set(version.by_code) == {"BED", "BED-SUB", "DIAG"}
