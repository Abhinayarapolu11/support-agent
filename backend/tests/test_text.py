"""Normalize, extract, redact, intent."""
from decimal import Decimal

import pytest

from app.text.extract import extract_entities
from app.text.normalize import normalize
from app.text.redact import redact


def test_normalize():
    assert normalize("  Hello   there “quoted” ’s  ") == 'Hello there "quoted" \'s'
    assert normalize("A\n\tB") == "A B"


def test_extract_emails_and_invoices():
    e = extract_entities("Mail Alice@Example.com or alice@example.com; refund inv-10001 and INV-10002")
    assert e.emails == ["alice@example.com"]
    assert e.invoice_ids == ["INV-10001", "INV-10002"]


@pytest.mark.parametrize("text,last4", [
    ("card ending in 4242", "4242"),
    ("my card ends in 4242", "4242"),
    ("card ending 4444", "4444"),
    ("last 4 digits are 1111", "1111"),
    ("last four: 3333", "3333"),
    ("ending with 5555", "5555"),
    ("I joined in 2026", None),
    ("invoice INV-10001", None),
])
def test_extract_card_last4(text, last4):
    assert extract_entities(text).card_last4 == last4


def test_extract_amounts_and_plans():
    e = extract_entities("charged $29.00 and $ 1,200, upgrade to Enterprise from pro")
    assert e.amounts == [Decimal("29.00"), Decimal("1200")]
    assert e.plans == ["enterprise", "pro"]


def test_redact():
    assert redact("email alice@example.com card ending in 4242") == "email [EMAIL] card ending in [CARD]"
    assert redact("last 4 digits are 1111") == "last 4 digits are [CARD]"
    assert redact("my card is 4242 4242 4242 4242") == "my card is [CARD_NUMBER]"
    assert redact("4242-4242-4242-4242") == "[CARD_NUMBER]"
    assert redact("refund INV-10001 for $29.00") == "refund INV-10001 for $29.00"


# ------------------------------------------------------------------ intent

@pytest.mark.parametrize("text,intent", [
    ("Hi there", "greeting"),
    ("thanks a lot!", "thanks"),
    ("ok bye", "goodbye"),
    ("I want a refund for INV-10001", "refund_request"),
    ("Can you refund INV-10001?", "refund_request"),
    ("Please cancel my subscription", "cancel_subscription"),
    ("I need to reset my 2FA", "reset_2fa"),
    ("upgrade me to enterprise please", "plan_change"),
    ("What plan am I on?", "account_status"),
    ("hello, what plan am I on?", "account_status"),
    ("What is your refund policy?", "policy_question"),
    ("How long do I have to get a refund?", "policy_question"),
    ("How do I cancel my subscription?", "policy_question"),
    ("Let me talk to a human", "talk_to_human"),
    ("write me a poem about cats", "out_of_scope"),
    ("my email is alice@example.com", "provide_info"),
    ("card ending in 4242", "provide_info"),
    ("blorp zzzz", "unknown"),
])
def test_classify_rules(classifier, text, intent):
    assert classifier.classify(text).intent == intent


def test_classify_sources_and_secondary(classifier):
    r = classifier.classify("Refund INV-10001 and then cancel my subscription")
    assert (r.intent, r.source, r.confidence) == ("refund_request", "rule", 1.0)
    assert r.secondary == ["cancel_subscription"]
    assert classifier.classify("Please cancel my subscription").secondary == []
    unknown = classifier.classify("blorp zzzz")
    assert unknown.source == "none" and unknown.secondary == []


@pytest.mark.parametrize("text,intent", [
    ("yes please", "confirm_yes"), ("go ahead", "confirm_yes"), ("ok", "confirm_yes"),
    ("no thanks", "confirm_no"), ("cancel", "confirm_no"), ("don't do it", "confirm_no"),
])
def test_classify_pending_confirmation(classifier, text, intent):
    assert classifier.classify(text, pending_confirmation=True).intent == intent


def test_without_pending_confirmation_yes_is_not_confirm(classifier):
    assert classifier.classify("yes please").intent != "confirm_yes"


def test_embedding_path(hash_embedder):
    from app.text.intent import IntentClassifier, IntentSpec

    spec = IntentSpec.model_validate({
        "intents": [
            {"name": "policy_question", "priority": 1, "patterns": [], "exemplars": ["quantum flux capacitor"]},
            {"name": "greeting", "priority": 2, "patterns": [], "exemplars": ["purple monkey dishwasher"]},
        ],
        "action_intents": [], "yes_patterns": [], "no_patterns": [],
        "question_patterns": [], "request_patterns": [],
    })
    clf = IntentClassifier(spec, hash_embedder)
    r = clf.classify("quantum flux capacitor")
    assert (r.intent, r.source) == ("policy_question", "embedding")
    assert r.confidence == pytest.approx(1.0, abs=1e-5)
    assert clf.classify("completely unrelated words").intent == "unknown"


@pytest.mark.parametrize("text", ["What is NimbusDesk?", "What does this app do?", "What can you do?",
                                  "Is this a real company?", "tell me about nimbusdesk"])
def test_questions_about_the_app_are_answered_from_the_help_articles(classifier, text):
    assert classifier.classify(text).intent == "policy_question"


def test_asking_for_help_with_a_refund_is_not_a_question_about_the_app(classifier):
    assert classifier.classify("what can you do about a refund for inv-10001").intent != "policy_question"
