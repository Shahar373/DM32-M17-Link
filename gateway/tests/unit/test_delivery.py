# SPDX-License-Identifier: MIT
"""Reliable-messaging application interface (core/delivery.py): SIMULATION / pure logic. No packet is sent and no protocol
is defined here; the wire contract is the firmware session's (F7)."""
from m17link_vgw.config import Config, load
from m17link_vgw.core.delivery import PLAIN_SMS, VD_ACK, Delivery, Policy, next_step, plan

ON = Policy(enabled=True, ack_timeout_s=30, max_attempts=3, ack_capable=frozenset({"SHAHAR-1"}))


def test_off_by_default_in_the_config():
    assert load(None, {}).messaging.reliable.enabled is False


def test_broadcast_and_plain_sms_are_never_retried():
    for dst in ("@ALL", "", "@GROUP"):
        p = plan(ON, dst=dst, text="hi", backend_can_ack=True)
        assert p.mode == PLAIN_SMS
        assert next_step(ON, p, attempts=1, transmitted_at=0.0, now=999.0, expires_at=None)[0] is Delivery.NOT_APPLICABLE
    assert plan(Policy(), dst="SHAHAR-1", text="hi", backend_can_ack=True).mode == PLAIN_SMS


def test_only_marked_stations_on_a_capable_backend_and_short_text_use_acks():
    assert plan(ON, dst="shahar-1", text="שלום", backend_can_ack=True).mode == VD_ACK
    assert plan(ON, dst="OTHER", text="hi", backend_can_ack=True).mode == PLAIN_SMS
    assert plan(ON, dst="SHAHAR-1", text="hi", backend_can_ack=False).mode == PLAIN_SMS      # no F7 / no ack path
    assert plan(ON, dst="SHAHAR-1", text="א" * 41, backend_can_ack=True).mode == PLAIN_SMS   # 82 bytes > 80


def test_receipt_missing_is_never_reported_as_delivered():
    p = plan(ON, dst="SHAHAR-1", text="hi", backend_can_ack=True)
    assert next_step(ON, p, attempts=1, transmitted_at=0.0, now=10.0, expires_at=None)[0] is Delivery.AWAITING_RECEIPT
    assert next_step(ON, p, attempts=1, transmitted_at=0.0, now=31.0, expires_at=None)[0] is Delivery.RETRY_DUE
    assert next_step(ON, p, attempts=3, transmitted_at=0.0, now=31.0, expires_at=None)[0] is Delivery.RECEIPT_MISSING
    assert next_step(ON, p, attempts=1, transmitted_at=0.0, now=31.0, expires_at=20.0)[0] is Delivery.RECEIPT_MISSING


def test_receipt_results():
    p = plan(ON, dst="SHAHAR-1", text="hi", backend_can_ack=True)
    for r, want in ((0, Delivery.RECEIPT_RECEIVED), (1, Delivery.RECEIPT_RECEIVED), (2, Delivery.REJECTED)):
        assert next_step(ON, p, attempts=1, transmitted_at=0.0, now=1.0, expires_at=None, receipt=r)[0] is want
