import pytest
from pathlib import Path
from unittest.mock import MagicMock
from curator.imap_downloader import _download_msg_ids

def test_download_msg_ids_avoid_duplicates(tmp_path):
    # Setup mock IMAP
    mock_mail = MagicMock()
    # fetch returns (status, list_of_responses)
    mock_mail.fetch.return_value = ("OK", [(b'ID (RFC822)', b"fake raw email data")])
    
    out_dir = tmp_path / "test_out"
    downloaded_set = set()
    
    # First download batch (IDs 1, 2)
    ids_batch_1 = [b"1", b"2"]
    count_1 = _download_msg_ids(mock_mail, ids_batch_1, out_dir, downloaded_set, None)
    
    assert count_1 == 2
    assert len(downloaded_set) == 2
    assert b"1" in downloaded_set
    assert b"2" in downloaded_set
    assert (out_dir / "1.eml").exists()
    assert (out_dir / "2.eml").exists()
    assert mock_mail.fetch.call_count == 2
    
    # Second download batch (IDs 2, 3) - ID 2 should be skipped!
    ids_batch_2 = [b"2", b"3"]
    count_2 = _download_msg_ids(mock_mail, ids_batch_2, out_dir, downloaded_set, None)
    
    assert count_2 == 1  # Only downloaded ID 3
    assert len(downloaded_set) == 3
    assert b"3" in downloaded_set
    assert (out_dir / "3.eml").exists()
    assert mock_mail.fetch.call_count == 3  # Only called fetch 1 more time

def test_download_msg_ids_max_emails(tmp_path):
    mock_mail = MagicMock()
    mock_mail.fetch.return_value = ("OK", [(b'ID (RFC822)', b"data")])
    
    out_dir = tmp_path / "test_max"
    downloaded_set = set()
    
    # Provide 5 IDs, but set max_emails=2
    ids_batch = [b"10", b"11", b"12", b"13", b"14"]
    count = _download_msg_ids(mock_mail, ids_batch, out_dir, downloaded_set, 2)
    
    assert count == 2
    # The last 2 elements should have been picked due to slice [-max_emails:]
    assert b"13" in downloaded_set
    assert b"14" in downloaded_set
    assert mock_mail.fetch.call_count == 2
