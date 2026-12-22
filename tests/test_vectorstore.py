import tempfile

from agents_mentor.storage.vectorstore import resolve_chroma_dir


def test_resolve_chroma_dir_local_returns_original(tmp_path, monkeypatch):
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    target = tmp_path / "chroma_local"
    assert not target.exists()
    resolved = resolve_chroma_dir(target)
    assert resolved == target
    assert target.is_dir()


def test_resolve_chroma_dir_lambda_copies_on_cold_start_only(tmp_path, monkeypatch):
    baked_dir = tmp_path / "baked_chroma"
    baked_dir.mkdir()
    (baked_dir / "chroma.sqlite3").write_text("baked", encoding="utf-8")

    fake_tmp = tmp_path / "ltmp"
    fake_tmp.mkdir()
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "iam-bot")
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(fake_tmp))

    # Cold start: copia el índice pre-indexado al directorio temporal escribible
    runtime_dir = resolve_chroma_dir(baked_dir)
    assert runtime_dir == fake_tmp / "agents_chroma"
    assert (runtime_dir / "chroma.sqlite3").read_text(encoding="utf-8") == "baked"

    # Warm invocation: no sobrescribe la memoria activa de sesiones en /tmp
    (runtime_dir / "chroma.sqlite3").write_text("warm", encoding="utf-8")
    runtime_dir_2 = resolve_chroma_dir(baked_dir)
    assert runtime_dir_2 == runtime_dir
    assert (runtime_dir_2 / "chroma.sqlite3").read_text(encoding="utf-8") == "warm"
