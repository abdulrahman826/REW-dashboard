from rinaaz.security import hash_password, verify_password


def test_hash_verifies_only_the_right_password():
    h = hash_password("s3cret")
    assert verify_password("s3cret", h)
    assert not verify_password("wrong", h)


def test_hashes_are_salted_and_garbage_is_rejected():
    assert hash_password("a") != hash_password("a")
    assert not verify_password("a", "x") and not verify_password("a", "bcrypt$aa$bb")
