from app.config import get_settings
from app.security import get_password_hash, verify_password


def test_settings_defaults():
    s = get_settings()
    assert s.LLM_PROVIDER == "mock"
    assert s.JWT_ALGORITHM == "HS256"
    assert s.ACCESS_TOKEN_EXPIRE_MINUTES == 30
    assert s.MAX_UPLOAD_MB == 25
    assert s.CHUNK_SIZE == 1000


def test_bcrypt_direct_roundtrip():
    h = get_password_hash("secret123")
    assert h != "secret123"
    assert verify_password("secret123", h) is True
    assert verify_password("wrong", h) is False
