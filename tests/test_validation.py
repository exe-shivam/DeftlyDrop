from api.validation import neutralize_csv_cell, sanitize_filename, validate_file_metadata


def test_sanitize_filename_blocks_traversal_and_control_chars():
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename(r"C:\Windows\System32\cmd.exe") == "cmd.exe"
    assert sanitize_filename("report\x00.pdf\n") == "report.pdf"
    assert sanitize_filename("..") == ""
    assert sanitize_filename("   ") == ""


def test_validate_file_metadata_enforces_size_and_dangerous_extensions():
    ok = validate_file_metadata("design.zip", 1024, max_file_bytes=2048, block_executables=True)
    assert ok.valid is True
    assert ok.sanitized_name == "design.zip"

    big = validate_file_metadata("video.mp4", 4096, max_file_bytes=2048)
    assert big.valid is False

    exe = validate_file_metadata("payload.exe", 512, max_file_bytes=2048, block_executables=True)
    assert exe.valid is False
    assert ".exe" in exe.reason


def test_neutralize_csv_cell_prevents_formula_injection():
    assert neutralize_csv_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert neutralize_csv_cell("+1+1") == "'+1+1"
    assert neutralize_csv_cell("@SUM(A1)") == "'@SUM(A1)"
    assert neutralize_csv_cell("completed") == "completed"
