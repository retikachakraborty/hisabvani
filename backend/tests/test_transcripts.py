from app.schemas import ExtractedProposal


def test_multilingual_synthetic_proposals_validate():
    samples = [
        {"type": "sale", "amount": 500, "payment_method": "credit", "customer_name": "Ramesh", "language": "Hindi", "is_transaction": True, "clarification_needed": False},
        {"type": "expense", "amount": 300, "category": "transport", "language": "Bengali", "is_transaction": True, "clarification_needed": False},
        {"type": "payment", "amount": 200, "customer_name": "Ramesh", "language": "Assamese", "is_transaction": True, "clarification_needed": False},
    ]
    assert all(ExtractedProposal.model_validate(item).is_transaction for item in samples)
