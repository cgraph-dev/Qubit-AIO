import pytest

from scripts.openbao_source import entries, fetch


@pytest.mark.parametrize("data", [
    {"PATH": "abc"}, {"QUBIT_BAO_KEY": "ab\nOTHER=1"},
    {"QUBIT_BAO_KEY": None}, {"QUBIT_BAO_KEY": "$(id)"}, [],
])
def test_bad_record(data):
    with pytest.raises(ValueError):
        entries(data)


def test_scoped_record():
    assert entries({"QUBIT_BAO_ONE": "abc+/="}) == ["QUBIT_BAO_ONE=abc+/="]


def test_reader_must_be_private(tmp_path):
    token = tmp_path / ".config/qubit-openbao/reader.token"
    token.parent.mkdir(parents=True)
    token.write_text("test")
    token.chmod(0o644)
    with pytest.raises(PermissionError):
        fetch(tmp_path)
