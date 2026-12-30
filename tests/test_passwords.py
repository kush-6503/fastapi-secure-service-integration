from password_utils import hash_password,verify

def test_password_hash_round_trip():
    password='valid-password-123'
    stored=hash_password(password)
    assert verify(password,stored)
    assert not verify('wrong',stored)
    assert password not in stored

def test_password_length():
    import pytest
    with pytest.raises(ValueError):hash_password('short')
