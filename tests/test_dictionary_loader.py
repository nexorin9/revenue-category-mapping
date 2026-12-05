"""任务 19 回归：闭集、别名冲突、版本号稳定、版本不匹配被拒。"""

import pytest

from revenue_category.dictionary import loader
from revenue_category.dictionary.loader import (
    DictionaryValidationError,
    VersionMismatchError,
    load_dictionary,
    assert_version_compatible,
)


def test_正常加载():
    d = load_dictionary(region="320100", batch="2021", effective_period="2026-10")
    assert d.version_id == loader.DICTIONARY_VERSION
    assert len(d.version.nodes) == 14
    assert d.hospital_rows


def test_版本号两次加载一致可复算():
    a = load_dictionary(region="320100", batch="2021")
    b = load_dictionary(region="320100", batch="2021")
    assert a.version.version_id == b.version.version_id
    assert a.version.version_id == a.version.compute_version()


def test_闭集校验拒绝自造类别(monkeypatch):
    original = loader._build_nodes

    def bad():
        nodes = list(original())
        nodes.append(type(nodes[0])(code="FAKE", name="自造类"))
        return tuple(nodes)

    monkeypatch.setattr(loader, "_build_nodes", bad)
    with pytest.raises(DictionaryValidationError, match="闭集"):
        load_dictionary()


def test_别名冲突校验(monkeypatch):
    monkeypatch.setattr(loader, "alias_conflicts", lambda: {"床位费": ["BED", "DIAG"]})
    with pytest.raises(DictionaryValidationError, match="别名冲突"):
        load_dictionary()


def test_版本匹配通过():
    d = load_dictionary()
    assert_version_compatible(d.version_id, d)  # 不抛


def test_版本不匹配被拒并列出可用版本():
    d = load_dictionary()
    with pytest.raises(VersionMismatchError) as exc:
        assert_version_compatible("outdated-version", d)
    assert d.version_id in str(exc.value)
    assert exc.value.declared == "outdated-version"


def test_空声明不校验():
    d = load_dictionary()
    assert_version_compatible(None, d)  # 不抛
