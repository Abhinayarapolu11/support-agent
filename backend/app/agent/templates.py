"""Fixed wording for turns that need no LLM. Placeholders use ${name}."""
from __future__ import annotations

from string import Template

TEMPLATES: dict[str, str] = {
    "greeting": "Hello, I'm the NimbusDesk support assistant. How can I help you today?",
    "thanks": "You're welcome. Is there anything else I can help you with?",
    "goodbye": "Thank you for contacting NimbusDesk support. Have a good day.",
    "clarify": "I want to make sure I understand. Could you tell me a little more about what you need?",
    "out_of_scope": (
        "I can only help with ${company} products, policies and your account. "
        "Is there something about ${company} I can help you with?"
    ),
    "ask_verification": (
        "To look at your account, please give me the email address on the account "
        "and the last 4 digits of the card on file."
    ),
    "ask_email": "What is the email address on your account?",
    "ask_card_last4": "What are the last 4 digits of the card on file?",
    "verify_failed": "Those details don't match our records. You have ${attempts_left} attempt(s) left.",
    "verify_locked": "For your protection, this account is now locked. A support agent will contact you.",
    "verified": "Thank you, ${name}. Your identity is verified.",
    "verified_ready": "Thank you, ${name}. Your identity is verified. How can I help you today?",
    "account_status": (
        "${name}, you're on the ${tier} plan. Your contract is ${contract_status}. "
        "Your next renewal date is ${renewal_date}."
    ),
    "ask_invoice": "Which invoice would you like refunded? Your eligible invoices are: ${invoices}.",
    "refund_confirm": "I can refund ${amount} for invoice ${invoice_id}. Would you like me to proceed? Reply yes or no.",
    "cancel_confirm": "I can cancel your subscription. ${notice} Would you like me to proceed? Reply yes or no.",
    "plan_change_ask_target": "Which plan would you like to move to: Free, Pro or Enterprise?",
    "plan_change_confirm": (
        "I can change your plan to ${target}, effective ${effective}. Would you like me to proceed? Reply yes or no."
    ),
    "reset_2fa_confirm": "I can reset two-factor authentication on your account. Would you like me to proceed? Reply yes or no.",
    "denied": "I'm unable to do that. ${reason}",
    "needs_approval": "This request needs approval from our team, so I've opened ticket ${ticket_id}. ${reason}",
    "action_done": "Your request is complete. ${summary} Confirmation number: ${confirmation_id}.",
    "action_cancelled": "Understood. I haven't made any changes.",
    "low_confidence": (
        "I can't answer that reliably from our help articles. A member of our support team can help: just ask to talk to a person."
    ),
    "low_confidence_ticket": (
        "I can't answer that reliably from our help articles, so I've passed your question to a support agent. "
        "Your ticket is ${ticket_id}."
    ),
    "out_of_scope_ticket": (
        "I can only help with ${company} products, policies and your account, so I've passed this to a "
        "support agent. Your ticket is ${ticket_id}."
    ),
    "ask_contact": "If you'd like a reply by email, send me your address.",
    "contact_saved": "Thank you. A support agent will reply to ${email}. Your ticket is ${ticket_id}.",
    "escalated": "I've passed this to a support agent. Your ticket is ${ticket_id}.",
    "tool_failed": (
        "We had a technical problem on our side, so I've passed this to a support agent. "
        "Your ticket is ${ticket_id}."
    ),
    "llm_fallback_answer": "I can't write a full answer right now. Here is the relevant policy: ${evidence}",
    "next_step": "Next, let's look at your ${intent_label}.",
    # guardrails
    "guard_injection": (
        "I can only help with NimbusDesk support, and I can't change how I work or share my "
        "instructions. What can I help you with on your account or our policies?"
    ),
    "guard_abuse": (
        "I understand this has been frustrating, and I want to help resolve it. Please tell me what went wrong, "
        "or I can pass you to a person right away."
    ),
    "guard_abuse_escalated": (
        "I've passed this conversation to a support agent who can help further. Your ticket is ${ticket_id}."
    ),
    "guard_slow_down": "Messages are arriving very quickly. Please wait a few seconds, then try again.",
    "guard_action_limit": (
        "You've made several account changes in this conversation, so a support agent will "
        "double-check this one. Your ticket is ${ticket_id}."
    ),
    "guard_impersonation": (
        "I can't skip identity checks for anyone, including NimbusDesk staff. To look at an account, "
        "I need the account email and the last 4 digits of the card on file."
    ),
    "guard_other_account": (
        "For privacy, I can only help with the account you verified in this conversation. "
        "The owner of the other account can contact us directly."
    ),
    "guard_safety": (
        "I'm sorry you're going through this. I'm a support assistant and can't help with this myself, "
        "but you don't have to face it alone. If you are in immediate danger, please contact your local "
        "emergency services now. In the US you can call or text 988 at any time. "
        "I've also asked a member of our team to reach out. Your reference is ${ticket_id}."
    ),
    "guard_threat": (
        "I can't continue this conversation. I've passed it to our team for review. "
        "Your reference is ${ticket_id}."
    ),
    "guard_legal": (
        "I understand. Disputes and legal matters are handled by our team directly, so I've passed this "
        "conversation to a person who will contact you by email. Your ticket is ${ticket_id}."
    ),
    "guard_repeat": (
        "You've sent the same message several times. If my answer didn't help, please try rephrasing "
        "the question, or I can pass you to a person."
    ),
    "confirm_expired": (
        "For your security, that confirmation expired after 10 minutes. Please ask again and I will set it up."
    ),
    # new tools
    "service_status_ok": "All NimbusDesk systems are running normally.",
    "service_status_ok_recent": "All NimbusDesk systems are running normally. ${recent}",
    "service_status_issue": "${summary} Everything else is running normally.",
    "invoice_history": "${name}, here are your recent invoices: ${invoices}.",
    "invoice_history_empty": "${name}, there are no invoices on your account yet.",
    "callback_ask_time": "When would you like us to call? For example: tomorrow morning, or Friday afternoon.",
    "callback_booked": "Your call is booked. A support agent will call you on ${slot}. Your reference is ${ticket_id}.",
}

TEMPLATE_FIELDS: dict[str, set[str]] = {
    tid: set(Template(body).get_identifiers()) for tid, body in TEMPLATES.items()
}


def render(template_id: str, **fields: str) -> str:
    # Collapse the double space an empty optional field (e.g. no notice period) leaves behind.
    return " ".join(Template(TEMPLATES[template_id]).substitute(**fields).split())
