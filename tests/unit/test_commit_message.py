from scripts.validate_commit_message import is_valid_subject, main


def test_commit_subject_convention_accepts_supported_types():
    assert is_valid_subject("fix(sesatlas 0.5.2): repair package layout")
    assert is_valid_subject("feat(sesatlas 1.2.0): add guarded sources")
    assert is_valid_subject("Merge branch 'dev'")


def test_commit_subject_convention_rejects_unversioned_subjects():
    assert not is_valid_subject("fix: repair package layout")
    assert not is_valid_subject("chore(sesatlas 0.5.2): tidy repository")


def test_commit_message_cli_reports_invalid_subject(tmp_path, capsys):
    message = tmp_path / "COMMIT_EDITMSG"
    message.write_text("plain subject\n\nbody\n", encoding="utf-8")

    assert main([str(message)]) == 1
    assert "Invalid commit subject" in capsys.readouterr().err
