import pytest

from rinaaz import envfile


def write(tmp_path, text):
    p = tmp_path / "x.env"
    p.write_text(text, encoding="utf-8")
    return p


def test_parsing(tmp_path):
    p = write(tmp_path, "# comment\n\nA=1\n  B = two words  \nC=\"quoted # x\"\nD='single'\nE=a=b=c\nF=\nG=$HOME\n")
    assert envfile.load(p) == {"A": "1", "B": "two words", "C": "quoted # x", "D": "single", "E": "a=b=c", "F": "",
                               "G": "$HOME"}


def test_bom_and_crlf(tmp_path):
    p = tmp_path / "x.env"
    p.write_bytes(b"\xef\xbb\xbfA=1\r\nB=2\r\n")
    assert envfile.load(p) == {"A": "1", "B": "2"}


@pytest.mark.parametrize("text,line", [("A=1\nnot a pair\n", 2), ("A=1\n\n=x\n", 3), ("1A=x\n", 1), ("A=\"open\n", 1)])
def test_malformed_reports_line_number_not_content(tmp_path, text, line):
    with pytest.raises(envfile.EnvFileError, match=f"line {line}") as e:
        envfile.load(write(tmp_path, text))
    assert "open" not in str(e.value) and "not a pair" not in str(e.value)


def test_missing_file(tmp_path):
    with pytest.raises(envfile.EnvFileError):
        envfile.load(tmp_path / "nope.env")


def test_apply_does_not_override(tmp_path):
    env = {"A": "keep"}
    assert envfile.apply(write(tmp_path, "A=new\nB=2\n"), env) == ["B"]
    assert env == {"A": "keep", "B": "2"}
