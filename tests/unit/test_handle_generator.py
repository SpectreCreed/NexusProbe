from app.services.handle_generator import generate_handle_candidates, is_role_address


def test_role_addresses_suppressed():
    assert is_role_address("admin@example.com") is True
    assert is_role_address("support+vip@company.io") is True
    assert generate_handle_candidates("info@company.com") == []


def test_dot_stripped_and_plus_tag_handled():
    cands = generate_handle_candidates("chinmay.cb98+newsletter@gmail.com")
    handles = [c.handle for c in cands]
    assert "chinmaycb98" in handles
    assert "chinmay.cb98" in handles
    assert handles[0] == "chinmaycb98"


def test_display_name_variants_added():
    cands = generate_handle_candidates("jdoe@example.com", display_name="Jane Doe", max_candidates=5)
    handles = [c.handle for c in cands]
    assert "janedoe" in handles
    assert "jane_doe" in handles
