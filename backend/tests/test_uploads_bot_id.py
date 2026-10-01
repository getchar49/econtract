import asyncio
from io import BytesIO
from unittest.mock import MagicMock, patch

from fastapi import UploadFile

from app.gateway.routers import uploads


def test_upload_files_with_bot_id(tmp_path):
    # Setup mock paths for different bots
    bot1_dir = tmp_path / "bot1"
    bot2_dir = tmp_path / "bot2"
    
    bot1_uploads = bot1_dir / "threads" / "thread1" / "user-data" / "uploads"
    bot2_uploads = bot2_dir / "threads" / "thread1" / "user-data" / "uploads"
    
    bot1_uploads.mkdir(parents=True)
    bot2_uploads.mkdir(parents=True)

    provider = MagicMock()
    provider.acquire.return_value = "local"
    sandbox = MagicMock()
    provider.get.return_value = sandbox

    # Helper to return correct dir based on bot_id
    def mock_ensure_uploads_dir(thread_id, bot_id="default"):
        if bot_id == "bot1":
            return bot1_uploads
        if bot_id == "bot2":
            return bot2_uploads
        return tmp_path / "default"

    with (
        patch.object(uploads, "ensure_uploads_dir", side_effect=mock_ensure_uploads_dir),
        patch.object(uploads, "get_sandbox_provider", return_value=provider),
        patch("app.gateway.routers.uploads.get_paths") as mock_get_paths,
    ):
        # Mock Paths object
        mock_paths = MagicMock()
        mock_paths.sandbox_uploads_dir.return_value = bot1_uploads
        mock_get_paths.return_value = mock_paths

        # Upload to bot1
        file1 = UploadFile(filename="bot1_file.txt", file=BytesIO(b"bot1 data"))
        result1 = asyncio.run(uploads.upload_files("thread1", files=[file1], bot_id="bot1"))
        
        assert result1.success is True
        assert (bot1_uploads / "bot1_file.txt").read_bytes() == b"bot1 data"
        assert not (bot2_uploads / "bot1_file.txt").exists()

        # Upload to bot2
        # Update mock for bot2
        mock_paths.sandbox_uploads_dir.return_value = bot2_uploads
        
        file2 = UploadFile(filename="bot2_file.txt", file=BytesIO(b"bot2 data"))
        result2 = asyncio.run(uploads.upload_files("thread1", files=[file2], bot_id="bot2"))
        
        assert result2.success is True
        assert (bot2_uploads / "bot2_file.txt").read_bytes() == b"bot2 data"
        assert not (bot1_uploads / "bot2_file.txt").exists()
