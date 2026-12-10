from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

from tokenscope.tokenizers import create_huggingface_counter, create_tiktoken_counter


def test_tiktoken_counter_uses_selected_encoding(monkeypatch) -> None:
    encoding = Mock()
    encoding.encode.return_value = [11, 12, 13]
    tiktoken = ModuleType("tiktoken")
    tiktoken.get_encoding = Mock(return_value=encoding)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "tiktoken", tiktoken)

    counter = create_tiktoken_counter("o200k_base")

    assert counter("example text") == 3
    tiktoken.get_encoding.assert_called_once_with("o200k_base")  # type: ignore[attr-defined]
    encoding.encode.assert_called_once_with("example text", disallowed_special=())


def test_huggingface_counter_loads_local_tokenizer_json(tmp_path: Path, monkeypatch) -> None:
    tokenizer_file = tmp_path / "tokenizer.json"
    tokenizer_file.write_text("{}", encoding="utf-8")
    fake_tokenizer = Mock()
    fake_tokenizer.encode.return_value = SimpleNamespace(ids=[1, 2, 3, 4])
    tokenizer_class = SimpleNamespace(from_file=Mock(return_value=fake_tokenizer))
    tokenizers = ModuleType("tokenizers")
    tokenizers.Tokenizer = tokenizer_class  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "tokenizers", tokenizers)

    counter = create_huggingface_counter(tokenizer_file)

    assert counter("hello") == 4
    tokenizer_class.from_file.assert_called_once_with(str(tokenizer_file.resolve()))
    fake_tokenizer.encode.assert_called_once_with("hello", add_special_tokens=False)
