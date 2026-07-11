from dalseogu_qr_confirm.qr_payload import make_escort_qr_payload, parse_escort_qr


def test_parse_escort_qr_payload() -> None:
    raw = make_escort_qr_payload("escort_1", "user_1")

    payload = parse_escort_qr(raw)

    assert payload.payload_type == "UAV_ESCORT_CONFIRM"
    assert payload.request_id == "escort_1"
    assert payload.user_id == "user_1"
